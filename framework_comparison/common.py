from __future__ import annotations

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_PATH = PROJECT_ROOT / "config" / "runtime.json"


def load_runtime() -> dict:
    if RUNTIME_PATH.exists():
        return json.loads(RUNTIME_PATH.read_text(encoding="utf-8"))
    return {
        "model": {
            "chat_model": "qwen38-agent:latest",
            "embedding_model": "qwen3-embedding:0.6b",
        },
        "providers": {
            "ollama": {
                "base_url": "http://127.0.0.1:11434"
            }
        },
    }


def model_settings() -> tuple[str, str, str]:
    cfg = load_runtime()
    model_cfg = cfg.get("model", {})
    ollama_cfg = cfg.get("providers", {}).get("ollama", {})
    return (
        str(model_cfg.get("chat_model", "qwen38-agent:latest")),
        str(model_cfg.get("embedding_model", "qwen3-embedding:0.6b")),
        str(ollama_cfg.get("base_url", "http://127.0.0.1:11434")).rstrip("/"),
    )
