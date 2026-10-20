# ========================================
# MyLocalAgent v1.7 - MCP Smoke Test
# Persistent Client Connection verification
# ========================================

import shutil
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from backend.mcp_bridge import (  # noqa: E402
    execute_mcp_tool,
    get_mcp_status,
    refresh_mcp_tools,
    restart_mcp_connections,
    shutdown_mcp_connections,
)


def show_server_status(label: str):
    print(f"\n[{label}] MCP connection status")

    status = get_mcp_status()

    for server_name, info in status.get(
        "servers",
        {},
    ).items():
        print(
            f" - {server_name}: "
            f"connected={info.get('connected')} "
            f"connection_id={info.get('connection_id')} "
            f"protocol={info.get('protocol_version')} "
            f"tools={info.get('tool_count')} "
            f"list_count={info.get('list_count')} "
            f"call_count={info.get('call_count')} "
            f"reconnect_count={info.get('reconnect_count')}"
        )

        if info.get("error"):
            print("   error:", info["error"])

    return status


print("=" * 70)
print("MyLocalAgent v1.7 MCP persistent connection smoke test")
print("=" * 70)

print("\n[1] Local prerequisites")
print("Python:", sys.executable)
print("Node:", shutil.which("node"))
print("npx:", shutil.which("npx"))

print("\n[2] Reload config + discovery")
schemas = refresh_mcp_tools()

tool_names = [
    schema["function"]["name"]
    for schema in schemas
]

for name in tool_names:
    print(" -", name)

status_after_discovery = show_server_status(
    "3"
)

# ------------------------------------------------------------
# Demo server: call the same MCP Server twice.
# Connection ID should remain unchanged.
# ------------------------------------------------------------

print("\n[4] Reuse the same demo MCP Client connection twice")

demo_tool = "mcp_demo__text_stats"

demo_before = (
    status_after_discovery
    .get("servers", {})
    .get("demo", {})
    .get("connection_id")
)

if demo_tool in tool_names:
    first = execute_mcp_tool(
        demo_tool,
        {
            "text": "First persistent MCP call"
        },
    )

    second = execute_mcp_tool(
        demo_tool,
        {
            "text": "Second persistent MCP call"
        },
    )

    print("First result:", first)
    print("Second result:", second)

    status_after_calls = show_server_status(
        "5"
    )

    demo_after = (
        status_after_calls
        .get("servers", {})
        .get("demo", {})
        .get("connection_id")
    )

    print("\nConnection reuse check:")
    print(" before:", demo_before)
    print(" after :", demo_after)

    if (
        demo_before
        and demo_after
        and demo_before == demo_after
    ):
        print(" PASS: two tools/call requests reused one MCP Client connection")
    else:
        print(" WARN: connection ID changed or was unavailable")

else:
    print("SKIP: demo tool was not discovered")


# ------------------------------------------------------------
# External Filesystem MCP Server.
# ------------------------------------------------------------

print("\n[6] External Filesystem MCP Server")

filesystem_list = (
    "mcp_filesystem__list_allowed_directories"
)
filesystem_read = (
    "mcp_filesystem__read_text_file"
)

if filesystem_list in tool_names:
    print("Allowed directories:")
    print(
        execute_mcp_tool(
            filesystem_list,
            {},
        )
    )
else:
    print(
        "SKIP: Filesystem MCP Server was not discovered. "
        "Check Node / npx and server status."
    )

hello_file = (
    PROJECT_ROOT
    / "data"
    / "mcp_workspace"
    / "hello.txt"
)

if filesystem_read in tool_names:
    print("\nRead hello.txt through persistent MCP connection:")
    print(
        execute_mcp_tool(
            filesystem_read,
            {
                "path": str(hello_file)
            },
        )
    )


# ------------------------------------------------------------
# Explicit reconnect test.
# ------------------------------------------------------------

print("\n[7] Explicitly rebuild all MCP Client connections")

old_demo_id = (
    get_mcp_status()
    .get("servers", {})
    .get("demo", {})
    .get("connection_id")
)

schemas_after_restart = restart_mcp_connections()

new_demo_id = (
    get_mcp_status()
    .get("servers", {})
    .get("demo", {})
    .get("connection_id")
)

print(" old demo connection:", old_demo_id)
print(" new demo connection:", new_demo_id)
print(" rediscovered tools:", len(schemas_after_restart))

if old_demo_id and new_demo_id and old_demo_id != new_demo_id:
    print(" PASS: explicit rebuild created a new Client connection")
else:
    print(" WARN: connection ID did not change or was unavailable")

show_server_status("8")

print("\n[9] Close all MCP connections")
shutdown_mcp_connections()
show_server_status("10")

print("\nDone.")
