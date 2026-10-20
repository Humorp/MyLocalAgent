# ========================================
# MyLocalAgent v1.8 - Remote MCP Demo
# Streamable HTTP + Bearer Token
# ========================================

from __future__ import annotations

import argparse
import os
import time
from datetime import datetime, timezone

import uvicorn
from pydantic import AnyHttpUrl

from mcp.server.auth.middleware.auth_context import (
    get_access_token,
)
from mcp.server.auth.provider import (
    AccessToken,
    TokenVerifier,
)
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import (
    TransportSecuritySettings,
)


TOKEN_ENV = "MYLOCALAGENT_REMOTE_MCP_TOKEN"
REQUIRED_SCOPE = "mcp:demo"
ISSUER_URL = "https://mylocalagent.local/auth"


def _resource_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/mcp"


class EnvironmentTokenVerifier(TokenVerifier):
    """
    教学用静态 Bearer Token verifier。

    真正生产环境通常应改成：
    - JWT 签名验证；或
    - RFC 7662 token introspection；或
    - 完整 OAuth 2.1 authorization flow。
    """

    def __init__(self, resource_url: str):
        self.resource_url = resource_url

    async def verify_token(
        self,
        token: str,
    ) -> AccessToken | None:
        expected = os.getenv(TOKEN_ENV)

        if not expected:
            return None

        if token != expected:
            return None

        return AccessToken(
            token=token,
            client_id="mylocalagent-v1.8",
            scopes=[REQUIRED_SCOPE],
            expires_at=int(time.time()) + 3600,
            resource=self.resource_url,
            subject="local-demo-user",
        )


def build_app(port: int):
    resource_url = _resource_url(port)

    mcp = MCPServer(
        "MyLocalAgent Remote Demo MCP",
        token_verifier=EnvironmentTokenVerifier(
            resource_url
        ),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(
                ISSUER_URL
            ),
            resource_server_url=AnyHttpUrl(
                resource_url
            ),
            required_scopes=[
                REQUIRED_SCOPE
            ],
            validate_token_resource=True,
        ),
    )

    @mcp.tool()
    def remote_echo(
        text: str,
    ) -> dict:
        """Echo text from the remote HTTP MCP server."""

        return {
            "source": "remote-mcp",
            "echo": text,
            "length": len(text),
        }

    @mcp.tool()
    def server_time() -> dict:
        """Return the remote MCP server UTC time."""

        return {
            "utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "source": "remote-mcp",
        }

    @mcp.tool()
    def whoami() -> dict:
        """Return the authenticated MCP principal metadata."""

        token = get_access_token()
        assert token is not None

        return {
            "subject": token.subject or "",
            "client_id": token.client_id,
            "scopes": token.scopes,
            "resource": str(
                token.resource
                or ""
            ),
        }

    # 只绑定 localhost，所以这里关闭 DNS rebinding 检查，
    # 与官方 SDK 的本地 HTTP 示例一致。
    no_dns_rebind = TransportSecuritySettings(
        enable_dns_rebinding_protection=False
    )

    return mcp.streamable_http_app(
        transport_security=no_dns_rebind
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--host",
        default="127.0.0.1",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
    )
    args = parser.parse_args()

    if not os.getenv(TOKEN_ENV):
        raise SystemExit(
            f"Missing environment variable: {TOKEN_ENV}"
        )

    print(
        "Remote MCP demo server: "
        f"http://{args.host}:{args.port}/mcp"
    )
    print(
        "Bearer token source: "
        f"environment variable {TOKEN_ENV}"
    )

    uvicorn.run(
        build_app(args.port),
        host=args.host,
        port=args.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
