# ========================================
# MyLocalAgent v2.2
# Runtime Health Check
# ========================================

from __future__ import annotations

from pathlib import Path

from backend.mcp_bridge import get_mcp_status
from backend.rag_manager import get_rag_status
from backend.web_bridge import get_web_status
from backend.runtime_config import (
    get_runtime_config,
)
from backend.model_providers import (
    get_chat_provider,
    get_embedding_provider,
)


def _check_model_providers() -> dict:
    try:
        chat_provider = get_chat_provider()
        embedding_provider = (
            get_embedding_provider()
        )

        chat_health = (
            chat_provider.health()
        )

        # 当前 chat / embedding 可能是同一个 Provider 实例，
        # 也可能在 v2.1 以后来自不同后端。
        if (
            embedding_provider
            is chat_provider
        ):
            embedding_health = (
                chat_health
            )
        else:
            embedding_health = (
                embedding_provider.health()
            )

        return {
            "ok": (
                chat_health.get("ok", False)
                and embedding_health.get(
                    "ok",
                    False,
                )
            ),
            "chat": chat_health,
            "embedding": embedding_health,
        }

    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
        }


def _check_rag() -> dict:
    try:
        status = get_rag_status()
        db_path = Path(status["database_path"])

        return {
            "ok": True,
            "database_path": str(db_path),
            "database_exists": db_path.exists(),
            "source_count": status["source_count"],
            "chunk_count": status["chunk_count"],
            "embedding_model": status["embedding_model"],
            "embedding_provider": status.get(
                "embedding_provider"
            ),
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
        }


def _check_web() -> dict:
    try:
        status = get_web_status()
        enabled = bool(status.get("enabled", True))
        dependencies_ok = (
            status.get("ddgs_installed", False)
            and status.get("bs4_installed", False)
            and status.get("requests_installed", False)
        )

        return {
            "ok": (not enabled) or dependencies_ok,
            **status,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
        }


def _check_mcp() -> dict:
    try:
        status = get_mcp_status()
        servers = status.get("servers", {})

        enabled = {
            name: info
            for name, info in servers.items()
            if info.get("enabled")
        }

        failed = {
            name: info.get("error")
            for name, info in enabled.items()
            if info.get("ok") is False
        }

        return {
            "ok": status.get(
                "sdk_installed",
                False,
            ) and not failed,
            "sdk_installed": status.get(
                "sdk_installed",
                False,
            ),
            "enabled_servers": len(enabled),
            "connected_servers": sum(
                1
                for info in enabled.values()
                if info.get("connected")
            ),
            "failed_servers": failed,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
        }


def run_health_check() -> dict:
    config = get_runtime_config()

    checks = {
        "config": {
            "ok": not bool(
                config.get("_meta", {}).get(
                    "validation_errors"
                )
            ),
            "errors": config.get(
                "_meta",
                {},
            ).get(
                "validation_errors",
                [],
            ),
        },
        "model_providers": (
            _check_model_providers()
        ),
        "rag": _check_rag(),
        "web": _check_web(),
        "mcp": _check_mcp(),
    }

    overall_ok = all(
        item.get("ok", False)
        for item in checks.values()
    )

    return {
        "ok": overall_ok,
        "checks": checks,
    }


if __name__ == "__main__":
    import json
    import sys

    report = run_health_check()
    print(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        )
    )
    sys.exit(0 if report["ok"] else 1)
