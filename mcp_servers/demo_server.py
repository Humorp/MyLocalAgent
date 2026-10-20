# ========================================
# MyLocalAgent v1.6 - Demo MCP Server
# ========================================

"""
一个独立的标准 MCP Server。

它并不知道 MyLocalAgent 的内部 Tool Registry；
MyLocalAgent 只通过 MCP 协议发现和调用这里的工具。

默认 transport = stdio：
宿主（MyLocalAgent）负责启动这个 Python 子进程，
然后通过 stdin / stdout 与它通信。
"""

import hashlib

from mcp.server import MCPServer


mcp = MCPServer(
    "MyLocalAgent Demo MCP"
)


@mcp.tool()
def text_stats(text: str) -> dict:
    """
    Analyze basic statistics of a text string.

    Returns character count, non-whitespace character count,
    UTF-8 byte count, line count, and whitespace-separated token count.
    """

    return {
        "characters": len(text),
        "non_whitespace_characters": sum(
            1
            for char in text
            if not char.isspace()
        ),
        "utf8_bytes": len(
            text.encode("utf-8")
        ),
        "lines": (
            text.count("\n") + 1
            if text
            else 0
        ),
        "whitespace_tokens": len(
            text.split()
        ),
    }


@mcp.tool()
def sha256_text(text: str) -> dict:
    """Compute the SHA-256 digest of a UTF-8 text string."""

    digest = hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()

    return {
        "algorithm": "SHA-256",
        "sha256": digest,
        "utf8_bytes": len(
            text.encode("utf-8")
        ),
    }


if __name__ == "__main__":
    # 不传参数时官方 SDK 默认使用 stdio transport。
    mcp.run()
