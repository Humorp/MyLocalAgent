# ========================================
# MyLocalAgent v1.8 Remote MCP Smoke Test
# Streamable HTTP + Bearer Token
# ========================================

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


TOKEN_ENV = "MYLOCALAGENT_REMOTE_MCP_TOKEN"
TEST_TOKEN = "mylocalagent-v1.8-smoke-token"
PORT = 8765


def wait_for_port(
    host: str,
    port: int,
    timeout: float = 12,
) -> None:
    deadline = time.time() + timeout

    while time.time() < deadline:
        try:
            with socket.create_connection(
                (host, port),
                timeout=0.5,
            ):
                return
        except OSError:
            time.sleep(0.2)

    raise TimeoutError(
        f"Remote MCP demo server did not open {host}:{port}"
    )


def connection_id(status: dict) -> str | None:
    return (
        status
        .get("servers", {})
        .get("remote_demo", {})
        .get("connection_id")
    )


def main() -> None:
    print("=" * 72)
    print("MyLocalAgent v1.8 Remote MCP smoke test")
    print("Streamable HTTP + environment Bearer Token")
    print("=" * 72)

    # 先给 Server 与 Client 准备相同的测试 Secret。
    os.environ[TOKEN_ENV] = TEST_TOKEN

    server_script = (
        PROJECT_ROOT
        / "mcp_servers"
        / "remote_demo_server.py"
    )

    server_env = os.environ.copy()

    print("\n[1] Start remote HTTP MCP demo server")

    process = subprocess.Popen(
        [
            sys.executable,
            str(server_script),
            "--port",
            str(PORT),
        ],
        cwd=str(PROJECT_ROOT),
        env=server_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        wait_for_port(
            "127.0.0.1",
            PORT,
        )

        print(
            f" PASS: server is listening on http://127.0.0.1:{PORT}/mcp"
        )

        # Server 已启动后再导入 Bridge，避免模块加载时提前 discovery。
        from backend import mcp_bridge

        # 这个测试只验证 remote_demo，避免受 Node / Filesystem MCP 影响。
        for name, config in mcp_bridge.MCP_SERVERS.items():
            config["enabled"] = (
                name == "remote_demo"
            )

        print("\n[2] Discover remote MCP tools using correct Bearer Token")

        schemas = mcp_bridge.restart_mcp_connections()
        names = [
            item["function"]["name"]
            for item in schemas
        ]

        for name in names:
            print(" -", name)

        expected = {
            "mcp_remote_demo__remote_echo",
            "mcp_remote_demo__whoami",
            "mcp_remote_demo__server_time",
        }

        if not expected.issubset(
            set(names)
        ):
            raise RuntimeError(
                "Remote MCP tools were not fully discovered"
            )

        first_status = mcp_bridge.get_mcp_status()
        first_id = connection_id(
            first_status
        )

        print("\n[3] Call remote_echo")
        print(
            mcp_bridge.execute_mcp_tool(
                "mcp_remote_demo__remote_echo",
                {
                    "text": "Hello from MyLocalAgent v1.8"
                },
            )
        )

        print("\n[4] Call whoami (server reads authenticated principal)")
        print(
            mcp_bridge.execute_mcp_tool(
                "mcp_remote_demo__whoami",
                {},
            )
        )

        second_status = mcp_bridge.get_mcp_status()
        second_id = connection_id(
            second_status
        )

        print("\nPersistent connection check:")
        print(" before:", first_id)
        print(" after :", second_id)

        if (
            first_id
            and second_id
            and first_id == second_id
        ):
            print(
                " PASS: remote tools/call reused one persistent MCP Client connection"
            )
        else:
            print(
                " WARN: remote connection ID changed or was unavailable"
            )

        print("\n[5] Deliberately use a wrong client token")

        os.environ[TOKEN_ENV] = (
            "definitely-wrong-token"
        )

        # 重建连接后，Client 会用错误 Authorization header。
        wrong_schemas = (
            mcp_bridge.restart_mcp_connections()
        )
        wrong_status = (
            mcp_bridge.get_mcp_status()
        )

        remote_status = (
            wrong_status
            .get("servers", {})
            .get("remote_demo", {})
        )

        print(
            " discovered tools with wrong token:",
            len(wrong_schemas),
        )
        print(
            " remote_demo ok:",
            remote_status.get("ok"),
        )
        print(
            " error:",
            remote_status.get("error"),
        )

        if remote_status.get("ok") is False:
            print(
                " PASS: remote MCP rejected the wrong Bearer Token"
            )
        else:
            print(
                " WARN: expected authentication failure was not observed"
            )

        print("\n[6] Restore correct token and reconnect")
        os.environ[TOKEN_ENV] = TEST_TOKEN

        restored = (
            mcp_bridge.restart_mcp_connections()
        )
        restored_names = {
            item["function"]["name"]
            for item in restored
        }

        if expected.issubset(
            restored_names
        ):
            print(
                " PASS: correct credential restored the remote MCP connection"
            )
        else:
            raise RuntimeError(
                "Remote MCP did not recover after restoring the credential"
            )

        print("\n[7] Shutdown MCP client connections")
        mcp_bridge.shutdown_mcp_connections()
        print(" PASS")

    finally:
        process.terminate()

        try:
            process.wait(
                timeout=5
            )
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(
                timeout=5
            )

        if process.stdout is not None:
            output = process.stdout.read()

            if output.strip():
                print("\n[remote server log]")
                print(output[-4000:])

    print("\nDone.")


if __name__ == "__main__":
    main()
