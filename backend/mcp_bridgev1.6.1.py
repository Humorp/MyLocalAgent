# ========================================
# MyLocalAgent v1.6 - MCP Bridge
# ========================================

"""
把标准 MCP Server 暴露的工具桥接到 MyLocalAgent。

这一层负责：
1. 通过 MCP 协议发现（list_tools）外部工具；
2. 把 MCP Tool Schema 转成 Ollama 能接受的 function tool schema；
3. 把模型发出的 MCP Tool Call 转成 MCP tools/call；
4. 把 MCP CallToolResult 转回 MyLocalAgent 统一 result dict。

v1.6 先使用 stdio transport：
MyLocalAgent 会把 MCP Server 作为本地子进程启动，
并通过 stdin/stdout 使用标准 MCP 协议通信。
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_SERVER_PATH = PROJECT_ROOT / "mcp_servers" / "demo_server.py"


# ========================================
# 1. MCP SDK 可用性
# ========================================

try:
    from mcp import Client, StdioServerParameters

    MCP_SDK_AVAILABLE = True
    MCP_IMPORT_ERROR = None

except ImportError as exc:  # 允许没有安装 mcp 时主程序仍能启动
    Client = None
    StdioServerParameters = None
    MCP_SDK_AVAILABLE = False
    MCP_IMPORT_ERROR = str(exc)


# ========================================
# 2. MCP Server 配置
# ========================================

# 后面要接更多 MCP Server，只需要继续往这里加配置。
MCP_SERVERS = {
    "demo": {
        "enabled": True,
        "transport": "stdio",
        "command": sys.executable,
        "args": [str(DEMO_SERVER_PATH)],
        "cwd": str(PROJECT_ROOT),
        "allowed": True,
        "timeout": 15,
    },
}

# 给模型暴露的工具名使用命名空间，避免与本地 Tool 重名。
# 例如：demo server 的 text_stats -> mcp_demo__text_stats
MCP_NAME_PREFIX = "mcp_"


# ========================================
# 3. Discovery Cache
# ========================================

_schema_cache: list[dict] | None = None
_tool_route_cache: dict[str, dict] = {}
_last_discovery_error: str | None = None
_cache_lock = threading.Lock()


def _exposed_tool_name(
    server_name: str,
    raw_tool_name: str,
) -> str:
    return (
        f"{MCP_NAME_PREFIX}"
        f"{server_name}__"
        f"{raw_tool_name}"
    )


def _make_stdio_params(config: dict):
    """把配置转成官方 SDK 的 StdioServerParameters。"""

    return StdioServerParameters(
        command=config["command"],
        args=config.get("args", []),
        cwd=config.get("cwd"),
        env=config.get("env"),
    )


async def _list_one_server_tools(
    server_name: str,
    config: dict,
) -> tuple[list[dict], dict[str, dict]]:
    """连接一个 MCP Server，发现它暴露的全部工具。"""

    if config.get("transport") != "stdio":
        raise ValueError(
            f"v1.6 暂只实现 stdio MCP Server：{server_name}"
        )

    params = _make_stdio_params(config)

    schemas: list[dict] = []
    routes: dict[str, dict] = {}

    async with Client(params) as client:
        cursor = None

        while True:
            page = await client.list_tools(
                cursor=cursor
            )

            for tool in page.tools:
                exposed_name = _exposed_tool_name(
                    server_name,
                    tool.name,
                )

                description = (
                    tool.description
                    or tool.title
                    or f"MCP tool {tool.name}"
                )

                # Ollama / OpenAI 风格 Function Tool Schema
                schemas.append(
                    {
                        "type": "function",
                        "function": {
                            "name": exposed_name,
                            "description": (
                                f"[MCP:{server_name}] "
                                f"{description}"
                            ),
                            "parameters": tool.input_schema,
                        },
                    }
                )

                routes[exposed_name] = {
                    "server_name": server_name,
                    "raw_tool_name": tool.name,
                }

            if page.next_cursor is None:
                break

            cursor = page.next_cursor

    return schemas, routes


async def _discover_all_tools_async() -> tuple[list[dict], dict[str, dict]]:
    schemas: list[dict] = []
    routes: dict[str, dict] = {}

    for server_name, config in MCP_SERVERS.items():
        if not config.get("enabled", False):
            continue

        server_schemas, server_routes = (
            await _list_one_server_tools(
                server_name,
                config,
            )
        )

        schemas.extend(server_schemas)
        routes.update(server_routes)

    return schemas, routes


def clear_mcp_cache() -> None:
    global _schema_cache
    global _tool_route_cache
    global _last_discovery_error

    with _cache_lock:
        _schema_cache = None
        _tool_route_cache = {}
        _last_discovery_error = None


def get_mcp_tool_schemas(
    force_refresh: bool = False,
) -> list[dict]:
    """
    返回全部已启用 MCP Server 的 Tool Schema。

    Discovery 结果会缓存，避免每次模型循环都重新启动 Server。
    """

    global _schema_cache
    global _tool_route_cache
    global _last_discovery_error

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
            schemas, routes = asyncio.run(
                _discover_all_tools_async()
            )

            _schema_cache = schemas
            _tool_route_cache = routes
            _last_discovery_error = None

            return list(schemas)

        except Exception as exc:
            _schema_cache = []
            _tool_route_cache = {}
            _last_discovery_error = str(exc)
            return []


def refresh_mcp_tools() -> list[dict]:
    clear_mcp_cache()
    return get_mcp_tool_schemas(
        force_refresh=True
    )


def is_mcp_tool(tool_name: str) -> bool:
    """判断给模型的工具名是否来自 MCP Server。"""

    if tool_name in _tool_route_cache:
        return True

    # 如果尚未 discovery，先尝试发现一次。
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
# 4. MCP Tool Call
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


async def _call_mcp_tool_async(
    exposed_tool_name: str,
    arguments: dict,
) -> dict:
    route = _tool_route_cache.get(
        exposed_tool_name
    )

    if route is None:
        # 服务器工具可能发生变化，强制 discovery 一次。
        await _discover_and_update_cache_async()
        route = _tool_route_cache.get(
            exposed_tool_name
        )

    if route is None:
        return {
            "success": False,
            "error_type": "mcp_unknown_tool",
            "error": (
                f"未找到 MCP 工具："
                f"{exposed_tool_name}"
            ),
        }

    server_name = route["server_name"]
    raw_tool_name = route["raw_tool_name"]
    config = MCP_SERVERS[server_name]

    if not config.get("allowed", False):
        return {
            "success": False,
            "error_type": "permission_denied",
            "error": (
                f"MCP Server {server_name} "
                "当前没有执行权限"
            ),
        }

    params = _make_stdio_params(config)

    async with Client(params) as client:
        result = await client.call_tool(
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
        "structured_content": structured_content,
        "content": content_blocks,
        "error_type": (
            "mcp_tool_error"
            if is_error
            else None
        ),
    }


async def _discover_and_update_cache_async() -> None:
    global _schema_cache
    global _tool_route_cache
    global _last_discovery_error

    schemas, routes = await _discover_all_tools_async()

    with _cache_lock:
        _schema_cache = schemas
        _tool_route_cache = routes
        _last_discovery_error = None


def execute_mcp_tool(
    tool_name: str,
    arguments: dict,
) -> dict:
    """同步包装：供现有同步 Tool Runtime / ThreadPool 调用。"""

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
        # 确保 route cache 已经建立。
        if tool_name not in _tool_route_cache:
            get_mcp_tool_schemas()

        route = _tool_route_cache.get(
            tool_name
        )

        timeout_seconds = 15

        if route is not None:
            config = MCP_SERVERS.get(
                route["server_name"],
                {},
            )
            timeout_seconds = config.get(
                "timeout",
                15,
            )

        return asyncio.run(
            asyncio.wait_for(
                _call_mcp_tool_async(
                    tool_name,
                    arguments,
                ),
                timeout=timeout_seconds,
            )
        )

    except asyncio.TimeoutError:
        return {
            "success": False,
            "error_type": "mcp_timeout",
            "error": (
                f"MCP 工具 {tool_name} "
                "执行超时"
            ),
        }

    except Exception as exc:
        return {
            "success": False,
            "error_type": "mcp_runtime_error",
            "error": str(exc),
        }


# ========================================
# 5. UI / Debug Status
# ========================================


def get_mcp_status() -> dict:
    return {
        "sdk_installed": MCP_SDK_AVAILABLE,
        "import_error": MCP_IMPORT_ERROR,
        "enabled_servers": [
            name
            for name, config in MCP_SERVERS.items()
            if config.get("enabled", False)
        ],
        "cached_tools": sorted(
            _tool_route_cache.keys()
        ),
        "last_discovery_error": _last_discovery_error,
    }
