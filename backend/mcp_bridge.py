# ========================================
# MyLocalAgent v1.8 - MCP Bridge
# Persistent MCP Client + Remote Streamable HTTP + Credentials
# ========================================

"""
把标准 MCP Server 暴露的工具桥接到 MyLocalAgent。

v1.7 重点：
1. 保留 v1.6.2 的 JSON 配置驱动、多 Server、allowlist / denylist；
2. 不再每次 tools/list / tools/call 都重新启动 MCP Server；
3. 新增 MCPConnectionManager：后台维护一个专用 asyncio Event Loop；
4. 每个启用的 MCP Server 拥有一个长期存活的 Client connection；
5. stdio Server 子进程在连接存活期间保持运行；
6. Tool Call 失败时自动重建该 Server 的 Client，并重试一次；
7. Streamlit 可以看到 connection_id、协议版本、调用次数等运行状态；
8. 支持主动“重建全部 MCP 连接”；
9. 支持远程 Streamable HTTP MCP Server；
10. Bearer Token 从环境变量读取，不把 Secret 写进 JSON 配置。

重要术语：
MCP Python SDK v2 对 2026-07-28 协议已经不再强调旧式 protocol session。
因此这里更准确地称为“长期 MCP Client connection”，而不是“协议 Session”。
对于 stdio transport，保持 Client connection 也意味着对应 MCP Server 子进程不会
在每次 Tool Call 后立即退出。
"""

from __future__ import annotations

import atexit
import asyncio
import concurrent.futures
import json
import os
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MCP_CONFIG_PATH = PROJECT_ROOT / "config" / "mcp_servers.json"

# 给模型暴露的工具名使用命名空间，避免与本地 Tool 重名。
# 例如：filesystem server 的 list_directory
# -> mcp_filesystem__list_directory
MCP_NAME_PREFIX = "mcp_"


# ========================================
# 1. MCP SDK 可用性
# ========================================

try:
    import httpx2

    from mcp import Client, StdioServerParameters
    from mcp.client.streamable_http import (
        streamable_http_client,
    )

    MCP_SDK_AVAILABLE = True
    MCP_IMPORT_ERROR = None

except ImportError as exc:  # 没装 SDK 时主程序仍能启动
    Client = None
    StdioServerParameters = None
    streamable_http_client = None
    httpx2 = None
    MCP_SDK_AVAILABLE = False
    MCP_IMPORT_ERROR = str(exc)


# ========================================
# 2. MCP Server 配置加载
# ========================================

_FALLBACK_SERVERS = {
    "demo": {
        "enabled": True,
        "transport": "stdio",
        "command": "${PYTHON}",
        "args": [
            "${PROJECT_ROOT}/mcp_servers/demo_server.py"
        ],
        "cwd": "${PROJECT_ROOT}",
        "allowed": True,
        "timeout": 15,
    }
}

MCP_SERVERS: dict[str, dict] = {}
_config_load_error: str | None = None


def _expand_placeholders(value):
    """递归展开 MCP 配置中的项目占位符。"""

    if isinstance(value, str):
        return (
            value
            .replace(
                "${PROJECT_ROOT}",
                str(PROJECT_ROOT),
            )
            .replace(
                "${PYTHON}",
                sys.executable,
            )
        )

    if isinstance(value, list):
        return [
            _expand_placeholders(item)
            for item in value
        ]

    if isinstance(value, dict):
        return {
            key: _expand_placeholders(item)
            for key, item in value.items()
        }

    return value


def _load_server_config_from_disk() -> dict[str, dict]:
    global _config_load_error

    try:
        raw = json.loads(
            MCP_CONFIG_PATH.read_text(
                encoding="utf-8"
            )
        )

        servers = (
            raw.get("mcpServers")
            or raw.get("servers")
        )

        if not isinstance(servers, dict):
            raise ValueError(
                "配置文件缺少 mcpServers / servers 对象"
            )

        expanded = _expand_placeholders(
            servers
        )

        _config_load_error = None
        return expanded

    except Exception as exc:
        _config_load_error = str(exc)

        return _expand_placeholders(
            _FALLBACK_SERVERS
        )


# 模块加载时先读一次配置。
MCP_SERVERS = _load_server_config_from_disk()


# ========================================
# 3. 通用工具函数
# ========================================


def _json_safe(value: Any):
    """把 Pydantic / 复杂对象尽量转换成可 JSON 序列化的值。"""

    if value is None:
        return None

    if isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if isinstance(value, dict):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [
            _json_safe(item)
            for item in value
        ]

    if hasattr(value, "model_dump"):
        return _json_safe(
            value.model_dump(
                mode="json"
            )
        )

    try:
        json.dumps(value)
        return value
    except TypeError:
        return str(value)


def _exposed_tool_name(
    server_name: str,
    raw_tool_name: str,
) -> str:
    return (
        f"{MCP_NAME_PREFIX}"
        f"{server_name}__"
        f"{raw_tool_name}"
    )


def _tool_is_exposed(
    config: dict,
    raw_tool_name: str,
) -> bool:
    """根据配置中的 allowlist / denylist 决定是否把工具交给模型。"""

    allowlist = config.get(
        "tool_allowlist"
    )

    denylist = config.get(
        "tool_denylist",
        [],
    )

    if (
        allowlist is not None
        and raw_tool_name not in allowlist
    ):
        return False

    if raw_tool_name in denylist:
        return False

    return True


def _transport_name(config: dict) -> str:
    return str(
        config.get("transport", "stdio")
    ).lower()


def _resolve_bearer_token(
    config: dict,
) -> tuple[str | None, str | None]:
    """
    返回 (token, token_env_name)。

    Secret 只从环境变量读取。配置文件只保存变量名，例如：

    "auth": {
        "type": "bearer",
        "token_env": "MYLOCALAGENT_REMOTE_MCP_TOKEN"
    }
    """

    auth = config.get("auth") or {}
    auth_type = str(
        auth.get("type", "none")
    ).lower()

    if auth_type in {
        "",
        "none",
        "null",
    }:
        return None, None

    if auth_type != "bearer":
        raise ValueError(
            "v1.8 当前只实现 none / bearer 两种远程 MCP 鉴权；"
            f"收到：{auth_type}"
        )

    token_env = auth.get("token_env")

    if not token_env:
        raise ValueError(
            "Bearer MCP 配置缺少 auth.token_env"
        )

    token = os.getenv(
        str(token_env)
    )

    if not token:
        raise RuntimeError(
            "远程 MCP 缺少凭证环境变量："
            f"{token_env}"
        )

    return token, str(token_env)


def _resolve_http_headers(
    config: dict,
) -> dict[str, str]:
    """构造远程 MCP HTTP Header，但绝不把 Token 写回配置或状态。"""

    headers: dict[str, str] = {}

    raw_headers = config.get(
        "headers",
        {},
    )

    if isinstance(raw_headers, dict):
        for key, value in raw_headers.items():
            headers[str(key)] = str(value)

    token, _ = _resolve_bearer_token(
        config
    )

    if token is not None:
        headers["Authorization"] = (
            f"Bearer {token}"
        )

    return headers


@asynccontextmanager
async def _open_mcp_client(
    config: dict,
):
    """
    统一打开一个 MCP Client。

    stdio：
        Client(StdioServerParameters(...))

    Streamable HTTP：
        httpx2.AsyncClient(headers/auth/timeout)
            ↓
        streamable_http_client(...)
            ↓
        Client(transport)

    这样远程 HTTP Client 与 MCP Client 的生命周期被放在同一个
    async context 中，长期 Worker 退出时会一起正确关闭。
    """

    transport = _transport_name(
        config
    )

    if transport == "stdio":
        target = StdioServerParameters(
            command=config["command"],
            args=config.get("args", []),
            cwd=config.get("cwd"),
            env=config.get("env"),
        )

        async with Client(target) as client:
            yield client

        return

    if transport in {
        "streamable-http",
        "streamable_http",
        "http",
        "https",
    }:
        url = config.get("url")

        if not url:
            raise ValueError(
                "Streamable HTTP MCP Server 缺少 url"
            )

        headers = _resolve_http_headers(
            config
        )

        http_timeout = float(
            config.get(
                "http_timeout",
                config.get(
                    "timeout",
                    30,
                ),
            )
        )

        async with httpx2.AsyncClient(
            headers=headers,
            timeout=http_timeout,
        ) as http_client:

            transport_context = (
                streamable_http_client(
                    str(url),
                    http_client=http_client,
                    terminate_on_close=bool(
                        config.get(
                            "terminate_on_close",
                            True,
                        )
                    ),
                )
            )

            async with Client(
                transport_context
            ) as client:
                yield client

        return

    raise ValueError(
        f"当前不支持的 MCP transport：{transport}"
    )


def _credential_summary(
    config: dict,
) -> dict:
    """只返回凭证元数据，永远不返回 Secret 本身。"""

    auth = config.get("auth") or {}
    auth_type = str(
        auth.get("type", "none")
    ).lower()
    token_env = auth.get("token_env")

    if auth_type in {
        "",
        "none",
        "null",
    }:
        return {
            "auth_type": "none",
            "credential_env": None,
            "credential_available": None,
        }

    return {
        "auth_type": auth_type,
        "credential_env": token_env,
        "credential_available": bool(
            token_env
            and os.getenv(
                str(token_env)
            )
        ),
    }

def _format_server_info(client) -> dict | None:
    info = getattr(
        client,
        "server_info",
        None,
    )

    if info is None:
        return None

    safe = _json_safe(info)

    if isinstance(safe, dict):
        return safe

    return {
        "value": safe
    }


# ========================================
# 4. 单 Server 长连接 Worker
# ========================================


class _MCPServerWorker:
    """
    一个 Worker 对应一个 MCP Server。

    关键设计：
    Client 的 async context manager 在 _run() 这个长期 Task 中进入，也在同一个
    Task 中退出。这样可以避免跨 Task 关闭 async context 所带来的生命周期问题。

    Tool 请求通过 asyncio.Queue 送给 Worker；真正的 list_tools / call_tool 可以
    创建子 Task 并发执行，因此不会破坏 v1.5 已经实现的并行 Tool Calls。
    """

    def __init__(
        self,
        server_name: str,
        config: dict,
    ):
        self.server_name = server_name
        self.config = dict(config)

        self.queue: asyncio.Queue | None = None
        self.ready: asyncio.Event | None = None
        self.task: asyncio.Task | None = None

        self.connected = False
        self.connection_id: str | None = None
        self.connected_at: float | None = None
        self.last_used_at: float | None = None
        self.last_error: str | None = None

        self.call_count = 0
        self.list_count = 0
        self.reconnect_count = 0

        self.protocol_version: str | None = None
        self.server_info: dict | None = None

        self._active_tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        if (
            self.task is not None
            and not self.task.done()
        ):
            return

        self.queue = asyncio.Queue()
        self.ready = asyncio.Event()
        self.task = asyncio.create_task(
            self._run(),
            name=(
                "mcp-worker-"
                f"{self.server_name}"
            ),
        )

        connect_timeout = float(
            self.config.get(
                "connect_timeout",
                self.config.get(
                    "timeout",
                    15,
                ),
            )
        )

        try:
            await asyncio.wait_for(
                self.ready.wait(),
                timeout=connect_timeout,
            )
        except asyncio.TimeoutError:
            await self.cancel()
            raise TimeoutError(
                f"MCP Server {self.server_name} "
                f"连接超过 {connect_timeout} 秒"
            )

        if not self.connected:
            raise RuntimeError(
                self.last_error
                or (
                    f"MCP Server {self.server_name} "
                    "连接失败"
                )
            )

    async def cancel(self) -> None:
        if self.task is None:
            return

        if not self.task.done():
            self.task.cancel()

        await asyncio.gather(
            self.task,
            return_exceptions=True,
        )

    async def stop(self) -> None:
        if self.task is None:
            return

        if self.task.done():
            await asyncio.gather(
                self.task,
                return_exceptions=True,
            )
            return

        if self.queue is None:
            await self.cancel()
            return

        loop = asyncio.get_running_loop()
        reply_future = loop.create_future()

        await self.queue.put(
            {
                "action": "stop",
                "future": reply_future,
            }
        )

        try:
            await asyncio.wait_for(
                reply_future,
                timeout=5,
            )
        except Exception:
            await self.cancel()
            return

        await asyncio.gather(
            self.task,
            return_exceptions=True,
        )

    async def request(
        self,
        action: str,
        payload: dict | None = None,
        timeout: float = 15,
    ):
        if (
            not self.connected
            or self.task is None
            or self.task.done()
            or self.queue is None
        ):
            raise RuntimeError(
                f"MCP Server {self.server_name} "
                "当前没有可用连接"
            )

        loop = asyncio.get_running_loop()
        reply_future = loop.create_future()

        await self.queue.put(
            {
                "action": action,
                "payload": payload or {},
                "future": reply_future,
            }
        )

        try:
            return await asyncio.wait_for(
                reply_future,
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            if not reply_future.done():
                reply_future.cancel()

            raise TimeoutError(
                f"MCP Server {self.server_name} "
                f"请求 {action} 超过 {timeout} 秒"
            )

    async def _run(self) -> None:
        assert self.ready is not None
        assert self.queue is not None

        try:
            # 这个 async with 在 Worker 的整个生命周期内保持打开。
            # v1.8 对 stdio 与 Streamable HTTP 使用同一套生命周期。
            async with _open_mcp_client(
                self.config
            ) as client:
                self.connected = True
                self.connection_id = (
                    uuid.uuid4().hex[:10]
                )
                self.connected_at = time.time()
                self.last_used_at = self.connected_at
                self.last_error = None

                protocol_version = getattr(
                    client,
                    "protocol_version",
                    None,
                )

                if protocol_version is not None:
                    self.protocol_version = str(
                        protocol_version
                    )

                self.server_info = (
                    _format_server_info(client)
                )

                self.ready.set()

                while True:
                    request = await self.queue.get()
                    action = request["action"]

                    if action == "stop":
                        future = request[
                            "future"
                        ]

                        if self._active_tasks:
                            await asyncio.gather(
                                *self._active_tasks,
                                return_exceptions=True,
                            )

                        if not future.done():
                            future.set_result(True)

                        break

                    task = asyncio.create_task(
                        self._handle_request(
                            client,
                            request,
                        )
                    )

                    self._active_tasks.add(
                        task
                    )

                    task.add_done_callback(
                        self._active_tasks.discard
                    )

        except asyncio.CancelledError:
            self.last_error = (
                "连接被取消"
            )
            raise

        except Exception as exc:
            self.last_error = str(exc)

            # 如果连接建立阶段就失败，要唤醒 start()。
            if not self.ready.is_set():
                self.ready.set()

            # 把还在队列里的请求都失败掉，避免调用方永久等待。
            if self.queue is not None:
                while not self.queue.empty():
                    pending = self.queue.get_nowait()
                    future = pending.get(
                        "future"
                    )

                    if (
                        future is not None
                        and not future.done()
                    ):
                        future.set_exception(
                            RuntimeError(
                                self.last_error
                            )
                        )

        finally:
            self.connected = False

            if (
                self.ready is not None
                and not self.ready.is_set()
            ):
                self.ready.set()

    async def _handle_request(
        self,
        client,
        request: dict,
    ) -> None:
        action = request["action"]
        payload = request.get(
            "payload",
            {},
        )
        future = request["future"]

        try:
            self.last_used_at = time.time()

            if action == "list_tools":
                self.list_count += 1

                tools = []
                cursor = None

                while True:
                    page = await client.list_tools(
                        cursor=cursor
                    )

                    tools.extend(page.tools)

                    if page.next_cursor is None:
                        break

                    cursor = page.next_cursor

                result = tools

            elif action == "call_tool":
                self.call_count += 1

                result = await client.call_tool(
                    payload["tool_name"],
                    payload.get(
                        "arguments",
                        {},
                    ),
                )

            else:
                raise ValueError(
                    f"未知 MCP Worker action：{action}"
                )

            self.last_used_at = time.time()

            if not future.done():
                future.set_result(result)

        except Exception as exc:
            self.last_error = str(exc)

            if not future.done():
                future.set_exception(exc)

    def snapshot(self) -> dict:
        return {
            "connected": self.connected,
            "connection_id": self.connection_id,
            "connected_at": self.connected_at,
            "last_used_at": self.last_used_at,
            "last_error": self.last_error,
            "call_count": self.call_count,
            "list_count": self.list_count,
            "reconnect_count": self.reconnect_count,
            "protocol_version": self.protocol_version,
            "server_info": self.server_info,
            "task_alive": bool(
                self.task is not None
                and not self.task.done()
            ),
        }


# ========================================
# 5. Host 级 MCP Connection Manager
# ========================================


class MCPConnectionManager:
    """
    MyLocalAgent Host 内部的 MCP Client Connection Manager。

    Streamlit / Agent Runtime 仍然是同步代码，所以 Manager 自己在后台开一个
    asyncio Event Loop。所有 MCP Client 生命周期都固定在这个 Event Loop 中。
    """

    def __init__(self):
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._loop_ready = threading.Event()
        self._start_lock = threading.Lock()

        # 以下对象只在后台 Event Loop 线程访问。
        self._workers: dict[
            str,
            _MCPServerWorker,
        ] = {}
        self._server_locks: dict[
            str,
            asyncio.Lock,
        ] = {}

    def _ensure_loop(self) -> None:
        if (
            self._thread is not None
            and self._thread.is_alive()
            and self._loop is not None
        ):
            return

        with self._start_lock:
            if (
                self._thread is not None
                and self._thread.is_alive()
                and self._loop is not None
            ):
                return

            self._loop_ready.clear()

            self._thread = threading.Thread(
                target=self._loop_main,
                name="MyLocalAgent-MCP-Loop",
                daemon=True,
            )
            self._thread.start()

            if not self._loop_ready.wait(
                timeout=5
            ):
                raise RuntimeError(
                    "MCP 后台 Event Loop 启动失败"
                )

    def _loop_main(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._loop_ready.set()

        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(
                loop
            )

            for task in pending:
                task.cancel()

            if pending:
                loop.run_until_complete(
                    asyncio.gather(
                        *pending,
                        return_exceptions=True,
                    )
                )

            loop.close()

    def _submit(
        self,
        coroutine,
        timeout: float | None = None,
    ):
        self._ensure_loop()

        assert self._loop is not None

        future = asyncio.run_coroutine_threadsafe(
            coroutine,
            self._loop,
        )

        try:
            return future.result(
                timeout=timeout
            )
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise TimeoutError(
                "等待 MCP 后台 Event Loop 超时"
            )

    async def _get_server_lock(
        self,
        server_name: str,
    ) -> asyncio.Lock:
        lock = self._server_locks.get(
            server_name
        )

        if lock is None:
            lock = asyncio.Lock()
            self._server_locks[
                server_name
            ] = lock

        return lock

    async def _ensure_worker_unlocked(
        self,
        server_name: str,
        config: dict,
    ) -> _MCPServerWorker:
        worker = self._workers.get(
            server_name
        )

        if (
            worker is not None
            and worker.connected
            and worker.task is not None
            and not worker.task.done()
        ):
            return worker

        if worker is not None:
            await worker.stop()

        worker = _MCPServerWorker(
            server_name,
            config,
        )

        self._workers[
            server_name
        ] = worker

        await worker.start()
        return worker

    async def _ensure_worker_async(
        self,
        server_name: str,
        config: dict,
    ) -> _MCPServerWorker:
        lock = await self._get_server_lock(
            server_name
        )

        async with lock:
            return await self._ensure_worker_unlocked(
                server_name,
                config,
            )

    async def _restart_server_async(
        self,
        server_name: str,
        config: dict,
    ) -> _MCPServerWorker:
        lock = await self._get_server_lock(
            server_name
        )

        async with lock:
            worker = self._workers.pop(
                server_name,
                None,
            )

            previous_reconnects = 0

            if worker is not None:
                previous_reconnects = (
                    worker.reconnect_count
                )
                await worker.stop()

            new_worker = _MCPServerWorker(
                server_name,
                config,
            )
            new_worker.reconnect_count = (
                previous_reconnects + 1
            )

            self._workers[
                server_name
            ] = new_worker

            await new_worker.start()
            return new_worker

    async def _list_tools_async(
        self,
        server_name: str,
        config: dict,
        timeout: float,
    ):
        worker = await self._ensure_worker_async(
            server_name,
            config,
        )

        return await worker.request(
            "list_tools",
            timeout=timeout,
        )

    async def _call_tool_async(
        self,
        server_name: str,
        config: dict,
        raw_tool_name: str,
        arguments: dict,
        timeout: float,
    ):
        worker = await self._ensure_worker_async(
            server_name,
            config,
        )

        try:
            return await worker.request(
                "call_tool",
                payload={
                    "tool_name": raw_tool_name,
                    "arguments": arguments,
                },
                timeout=timeout,
            )

        except Exception:
            # Transport / connection 异常时自动重建一次。
            # Tool 自己返回 is_error 不会走这里，因为那是正常 MCP Result。
            worker = await self._restart_server_async(
                server_name,
                config,
            )

            return await worker.request(
                "call_tool",
                payload={
                    "tool_name": raw_tool_name,
                    "arguments": arguments,
                },
                timeout=timeout,
            )

    async def _close_all_async(self) -> None:
        workers = list(
            self._workers.values()
        )
        self._workers = {}

        if workers:
            await asyncio.gather(
                *(
                    worker.stop()
                    for worker in workers
                ),
                return_exceptions=True,
            )

    async def _status_async(self) -> dict[str, dict]:
        return {
            name: worker.snapshot()
            for name, worker
            in self._workers.items()
        }

    def list_tools(
        self,
        server_name: str,
        config: dict,
    ):
        timeout = float(
            config.get("timeout", 15)
        )

        # 给连接建立/重连留一点额外时间。
        return self._submit(
            self._list_tools_async(
                server_name,
                config,
                timeout,
            ),
            timeout=timeout + 5,
        )

    def call_tool(
        self,
        server_name: str,
        config: dict,
        raw_tool_name: str,
        arguments: dict,
    ):
        timeout = float(
            config.get("timeout", 15)
        )

        return self._submit(
            self._call_tool_async(
                server_name,
                config,
                raw_tool_name,
                arguments,
                timeout,
            ),
            # 最坏情况包含一次失败 + 一次重连重试。
            timeout=(timeout * 2) + 10,
        )

    def close_all(self) -> None:
        if (
            self._thread is None
            or not self._thread.is_alive()
            or self._loop is None
        ):
            return

        try:
            self._submit(
                self._close_all_async(),
                timeout=10,
            )
        except Exception:
            pass

    def restart_all(self) -> None:
        # 连接会在下一次 discovery / tool call 时按需重新建立。
        self.close_all()

    def status(self) -> dict[str, dict]:
        if (
            self._thread is None
            or not self._thread.is_alive()
            or self._loop is None
        ):
            return {}

        try:
            return self._submit(
                self._status_async(),
                timeout=3,
            )
        except Exception:
            return {}

    def shutdown(self) -> None:
        if (
            self._thread is None
            or not self._thread.is_alive()
            or self._loop is None
        ):
            return

        self.close_all()

        try:
            self._loop.call_soon_threadsafe(
                self._loop.stop
            )
        except Exception:
            pass

        if (
            self._thread is not None
            and self._thread is not threading.current_thread()
        ):
            self._thread.join(
                timeout=3
            )

        self._thread = None
        self._loop = None


_connection_manager = MCPConnectionManager()
atexit.register(_connection_manager.shutdown)


# ========================================
# 6. Discovery Cache / Server Status
# ========================================

_schema_cache: list[dict] | None = None
_tool_route_cache: dict[str, dict] = {}
_last_discovery_error: str | None = None
_server_discovery_status: dict[str, dict] = {}
_cache_lock = threading.Lock()


def clear_mcp_cache() -> None:
    global _schema_cache
    global _tool_route_cache
    global _last_discovery_error
    global _server_discovery_status

    with _cache_lock:
        _schema_cache = None
        _tool_route_cache = {}
        _last_discovery_error = None
        _server_discovery_status = {}


def reload_mcp_config() -> dict[str, dict]:
    """
    重新读取 JSON 配置。

    配置改变后旧连接必须全部断开；下一次 discovery 会用新配置重建。
    """

    global MCP_SERVERS

    _connection_manager.restart_all()

    MCP_SERVERS = (
        _load_server_config_from_disk()
    )

    clear_mcp_cache()
    return MCP_SERVERS


def _schemas_and_routes_from_tools(
    server_name: str,
    config: dict,
    tools: list,
) -> tuple[list[dict], dict[str, dict]]:
    schemas: list[dict] = []
    routes: dict[str, dict] = {}

    for tool in tools:
        if not _tool_is_exposed(
            config,
            tool.name,
        ):
            continue

        exposed_name = _exposed_tool_name(
            server_name,
            tool.name,
        )

        description = (
            tool.description
            or getattr(tool, "title", None)
            or f"MCP tool {tool.name}"
        )

        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": exposed_name,
                    "description": (
                        f"[MCP:{server_name}] "
                        f"{description}"
                    ),
                    "parameters": (
                        tool.input_schema
                    ),
                },
            }
        )

        routes[exposed_name] = {
            "server_name": server_name,
            "raw_tool_name": tool.name,
        }

    return schemas, routes


def _discover_all_tools_sync() -> tuple[
    list[dict],
    dict[str, dict],
    dict[str, dict],
]:
    schemas: list[dict] = []
    routes: dict[str, dict] = {}
    statuses: dict[str, dict] = {}

    for server_name, config in MCP_SERVERS.items():
        enabled = bool(
            config.get("enabled", False)
        )

        credential = _credential_summary(
            config
        )

        statuses[server_name] = {
            "enabled": enabled,
            "transport": config.get(
                "transport",
                "unknown",
            ),
            "url": config.get("url"),
            **credential,
            "tool_count": 0,
            "ok": None,
            "error": None,
        }

        if not enabled:
            continue

        try:
            tools = _connection_manager.list_tools(
                server_name,
                config,
            )

            (
                server_schemas,
                server_routes,
            ) = _schemas_and_routes_from_tools(
                server_name,
                config,
                tools,
            )

            schemas.extend(server_schemas)
            routes.update(server_routes)

            statuses[server_name][
                "tool_count"
            ] = len(server_schemas)
            statuses[server_name]["ok"] = True

        except Exception as exc:
            statuses[server_name]["ok"] = False
            statuses[server_name][
                "error"
            ] = str(exc)

            # 单个 Server 失败不影响其他 Server。
            continue

    return schemas, routes, statuses


def get_mcp_tool_schemas(
    force_refresh: bool = False,
) -> list[dict]:
    """
    返回全部已启用 MCP Server 的 Tool Schema。

    v1.7 的 discovery 会建立 Client connection，并在 discovery 完成后继续保持连接，
    后续 Tool Call 直接复用。
    """

    global _schema_cache
    global _tool_route_cache
    global _last_discovery_error
    global _server_discovery_status

    if not MCP_SDK_AVAILABLE:
        _last_discovery_error = (
            "MCP Python SDK 未安装："
            f"{MCP_IMPORT_ERROR}"
        )
        return []

    with _cache_lock:
        if (
            _schema_cache is not None
            and not force_refresh
        ):
            return list(_schema_cache)

    try:
        (
            schemas,
            routes,
            statuses,
        ) = _discover_all_tools_sync()

        errors = [
            f"{name}: {status['error']}"
            for name, status
            in statuses.items()
            if status.get("ok") is False
        ]

        with _cache_lock:
            _schema_cache = schemas
            _tool_route_cache = routes
            _server_discovery_status = statuses
            _last_discovery_error = (
                " | ".join(errors)
                if errors
                else None
            )

        return list(schemas)

    except Exception as exc:
        with _cache_lock:
            _schema_cache = []
            _tool_route_cache = {}
            _server_discovery_status = {}
            _last_discovery_error = str(exc)

        return []


def refresh_mcp_tools() -> list[dict]:
    """
    重新读取 config/mcp_servers.json，关闭旧连接并重新 discovery。
    """

    reload_mcp_config()

    return get_mcp_tool_schemas(
        force_refresh=True
    )


def restart_mcp_connections() -> list[dict]:
    """
    不改 JSON 配置，只关闭当前所有 MCP Client connection 并重新 discovery。
    """

    _connection_manager.restart_all()
    clear_mcp_cache()

    return get_mcp_tool_schemas(
        force_refresh=True
    )


def shutdown_mcp_connections() -> None:
    """主动断开全部 MCP Client connection。"""

    _connection_manager.restart_all()
    clear_mcp_cache()


def is_mcp_tool(tool_name: str) -> bool:
    if tool_name in _tool_route_cache:
        return True

    if _schema_cache is None:
        get_mcp_tool_schemas()

    return tool_name in _tool_route_cache


def get_tool_source(tool_name: str) -> str:
    return (
        "mcp"
        if is_mcp_tool(tool_name)
        else "native"
    )


# ========================================
# 7. MCP Tool Call
# ========================================


def execute_mcp_tool(
    tool_name: str,
    arguments: dict,
) -> dict:
    """
    同步包装：供现有同步 Agent Runtime / ThreadPool 调用。

    真正的 MCP Client 由后台 Connection Manager 长期持有。
    """

    if not MCP_SDK_AVAILABLE:
        return {
            "success": False,
            "error_type": "mcp_sdk_missing",
            "error": (
                "尚未安装 MCP Python SDK。"
                "请安装 mcp>=2,<3 后重启 Streamlit。"
            ),
        }

    try:
        if tool_name not in _tool_route_cache:
            get_mcp_tool_schemas()

        route = _tool_route_cache.get(
            tool_name
        )

        if route is None:
            # 缓存可能旧了，强制 discovery 一次。
            get_mcp_tool_schemas(
                force_refresh=True
            )
            route = _tool_route_cache.get(
                tool_name
            )

        if route is None:
            return {
                "success": False,
                "error_type": "mcp_unknown_tool",
                "error": (
                    "未找到 MCP 工具："
                    f"{tool_name}"
                ),
            }

        server_name = route[
            "server_name"
        ]
        raw_tool_name = route[
            "raw_tool_name"
        ]
        config = MCP_SERVERS[
            server_name
        ]

        if not config.get(
            "allowed",
            False,
        ):
            return {
                "success": False,
                "error_type": (
                    "permission_denied"
                ),
                "error": (
                    f"MCP Server {server_name} "
                    "当前没有执行权限"
                ),
            }

        if not _tool_is_exposed(
            config,
            raw_tool_name,
        ):
            return {
                "success": False,
                "error_type": (
                    "mcp_tool_not_allowed"
                ),
                "error": (
                    f"MCP Tool {raw_tool_name} "
                    f"未被 Server {server_name} 的配置授权"
                ),
            }

        result = _connection_manager.call_tool(
            server_name,
            config,
            raw_tool_name,
            arguments,
        )

        content_blocks = []

        for block in getattr(
            result,
            "content",
            [],
        ):
            content_blocks.append(
                _json_safe(block)
            )

        structured_content = _json_safe(
            getattr(
                result,
                "structured_content",
                None,
            )
        )

        is_error = bool(
            getattr(
                result,
                "is_error",
                False,
            )
        )

        return {
            "success": not is_error,
            "source": "mcp",
            "server": server_name,
            "tool": raw_tool_name,
            "structured_content": (
                structured_content
            ),
            "content": content_blocks,
            "error_type": (
                "mcp_tool_error"
                if is_error
                else None
            ),
        }

    except TimeoutError as exc:
        return {
            "success": False,
            "error_type": "mcp_timeout",
            "error": str(exc),
        }

    except Exception as exc:
        return {
            "success": False,
            "error_type": "mcp_runtime_error",
            "error": str(exc),
        }


# ========================================
# 8. UI / Debug Status
# ========================================


def get_mcp_status() -> dict:
    """返回 Streamlit / Debug 页面需要的 MCP 状态。"""

    connection_status = (
        _connection_manager.status()
    )

    server_statuses = {}

    for name, config in MCP_SERVERS.items():
        discovery = _server_discovery_status.get(
            name,
            {},
        )

        connection = connection_status.get(
            name,
            {},
        )

        credential = _credential_summary(
            config
        )

        server_statuses[name] = {
            "enabled": bool(
                config.get("enabled", False)
            ),
            "transport": config.get(
                "transport",
                "unknown",
            ),
            "allowed": bool(
                config.get("allowed", False)
            ),
            **credential,
            "tool_count": discovery.get(
                "tool_count",
                0,
            ),
            "ok": discovery.get("ok"),
            "error": (
                discovery.get("error")
                or connection.get(
                    "last_error"
                )
            ),
            "command": config.get("command"),
            "url": config.get("url"),

            # v1.7 connection runtime 状态
            "connected": connection.get(
                "connected",
                False,
            ),
            "connection_id": connection.get(
                "connection_id"
            ),
            "protocol_version": connection.get(
                "protocol_version"
            ),
            "server_info": connection.get(
                "server_info"
            ),
            "call_count": connection.get(
                "call_count",
                0,
            ),
            "list_count": connection.get(
                "list_count",
                0,
            ),
            "reconnect_count": connection.get(
                "reconnect_count",
                0,
            ),
            "connected_at": connection.get(
                "connected_at"
            ),
            "last_used_at": connection.get(
                "last_used_at"
            ),
        }

    return {
        "sdk_installed": MCP_SDK_AVAILABLE,
        "import_error": MCP_IMPORT_ERROR,
        "config_path": str(MCP_CONFIG_PATH),
        "config_error": _config_load_error,
        "connection_mode": (
            "persistent-client-connections"
        ),
        "remote_http_supported": True,
        "credential_policy": (
            "environment-variables-only"
        ),
        "enabled_servers": [
            name
            for name, config
            in MCP_SERVERS.items()
            if config.get("enabled", False)
        ],
        "servers": server_statuses,
        "cached_tools": sorted(
            _tool_route_cache.keys()
        ),
        "last_discovery_error": (
            _last_discovery_error
        ),
    }
