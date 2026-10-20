# ========================================
# MyLocalAgent v2.4
# Unified Runtime Configuration
# ========================================

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from threading import RLock


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "runtime.json"

_DEFAULT_CONFIG = {
    "app": {
        "name": "MyLocalAgent",
        "version": "2.4",
        "environment": "local",
    },
    "model": {
        # v2.0 开始把“聊天模型”和“Embedding 模型”的 Provider 分开。
        # 目前两者仍然都使用 Ollama；v2.1 可以只把 chat_provider
        # 切到 llama_cpp，而保留 embedding_provider = ollama。
        "provider": "ollama",
        "chat_provider": "ollama",
        "embedding_provider": "ollama",
        "chat_model": "qwen38-agent:latest",
        "embedding_model": "qwen3-embedding:0.6b",
    },
    "providers": {
        "ollama": {
            "base_url": "http://127.0.0.1:11434",
            "connect_timeout_seconds": 10,
            "read_timeout_seconds": 600,
        },
        "llama_cpp": {
            "model_path": "auto_ollama",
            "ollama_model": "qwen38-agent:latest",
            "ollama_models_dir": "${OLLAMA_MODELS}",
            "n_ctx": 32768,
            "n_gpu_layers": -1,
            "n_batch": 512,
            "n_threads": 8,
            "flash_attn": True,
            "offload_kqv": True,
            "chat_format": None,
            "temperature": 0.6,
            "top_p": 0.95,
            "top_k": 20,
            "min_p": 0.0,
            "repeat_penalty": 1.05,
            "max_tokens": 4096,
            "verbose": False,
        },
    },
    "agent": {
        "max_iterations": 5,
        "max_parallel_tools": 4,
        "history_messages": 12,
    },
    "multi_agent": {
        "max_workers": 3,
        "max_plan_tasks": 3,
    },
    "rag": {
        "chunk_size": 1200,
        "chunk_overlap": 200,
        "default_top_k": 5,
        "max_top_k": 8,
    },
    "web": {
        "enabled": True,
        "search_backend": "ddgs",
        "region": "wt-wt",
        "safesearch": "moderate",
        "search_timeout_seconds": 12,
        "default_max_results": 5,
        "max_results": 8,
        "fetch_timeout_seconds": 15,
        "max_page_chars": 12000,
        "max_download_bytes": 2000000,
        "max_redirects": 5,
        "user_agent": "MyLocalAgent/2.2 (+local educational web agent)",
    },
    "observability": {
        "enabled": True,
        "log_level": "INFO",
        "log_file": "data/logs/runtime.jsonl",
        "max_recent_events": 200,
    },
    "health": {
        "request_timeout_seconds": 5,
    },
    "evaluation": {
        "cases_file": "config/eval_cases.json",
        "reports_dir": "data/evaluations",
        "default_suite": "core",
        "pass_score": 80,
        "judge_enabled_by_default": False,
        "judge_weight": 0.30,
        "recent_reports": 10,
    },
}

_ENV_OVERRIDES = {
    "MYLOCALAGENT_CHAT_PROVIDER": ("model", "chat_provider", str),
    "MYLOCALAGENT_EMBED_PROVIDER": ("model", "embedding_provider", str),
    "MYLOCALAGENT_CHAT_MODEL": ("model", "chat_model", str),
    "MYLOCALAGENT_EMBED_MODEL": ("model", "embedding_model", str),
    # 兼容环境变量：Provider 专属配置在 load 后单独处理。
    "MYLOCALAGENT_AGENT_MAX_ITERATIONS": ("agent", "max_iterations", int),
    "MYLOCALAGENT_MAX_PARALLEL_TOOLS": ("agent", "max_parallel_tools", int),
    "MYLOCALAGENT_MULTI_MAX_WORKERS": ("multi_agent", "max_workers", int),
    "MYLOCALAGENT_RAG_CHUNK_SIZE": ("rag", "chunk_size", int),
    "MYLOCALAGENT_RAG_CHUNK_OVERLAP": ("rag", "chunk_overlap", int),
    "MYLOCALAGENT_WEB_MAX_RESULTS": ("web", "default_max_results", int),
    "MYLOCALAGENT_WEB_REGION": ("web", "region", str),
    "MYLOCALAGENT_LOG_LEVEL": ("observability", "log_level", str),
    "MYLOCALAGENT_EVAL_PASS_SCORE": ("evaluation", "pass_score", float),
}

_lock = RLock()
_cached_config: dict | None = None
_cached_mtime_ns: int | None = None


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)

    for key, value in override.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = _deep_merge(
                result[key],
                value,
            )
        else:
            result[key] = copy.deepcopy(value)

    return result


def _apply_env_overrides(config: dict) -> dict:
    result = copy.deepcopy(config)

    for env_name, (section, key, caster) in _ENV_OVERRIDES.items():
        raw_value = os.getenv(env_name)

        if raw_value is None:
            continue

        try:
            value = caster(raw_value)
        except (TypeError, ValueError):
            continue

        result.setdefault(section, {})[key] = value

    ollama_base_url = os.getenv(
        "MYLOCALAGENT_OLLAMA_BASE_URL"
    )
    if ollama_base_url:
        result.setdefault(
            "providers", {}
        ).setdefault(
            "ollama", {}
        )["base_url"] = ollama_base_url

    gguf_path = os.getenv(
        "MYLOCALAGENT_GGUF_PATH"
    )
    if gguf_path:
        result.setdefault(
            "providers", {}
        ).setdefault(
            "llama_cpp", {}
        )["model_path"] = gguf_path

    return result


def _validate(config: dict) -> list[str]:
    errors: list[str] = []

    model = config.get("model", {})
    agent = config.get("agent", {})
    rag = config.get("rag", {})

    chat_provider = str(
        model.get("chat_provider")
        or model.get("provider")
        or ""
    ).strip()
    embedding_provider = str(
        model.get("embedding_provider")
        or model.get("provider")
        or ""
    ).strip()

    if not chat_provider:
        errors.append("model.chat_provider 不能为空")

    if not embedding_provider:
        errors.append("model.embedding_provider 不能为空")

    providers = config.get("providers", {})

    if chat_provider not in providers:
        errors.append(
            f"providers 中没有 chat_provider：{chat_provider}"
        )

    if embedding_provider not in providers:
        errors.append(
            f"providers 中没有 embedding_provider：{embedding_provider}"
        )

    if not str(model.get("chat_model", "")).strip():
        errors.append("model.chat_model 不能为空")

    if int(agent.get("max_iterations", 0)) < 1:
        errors.append("agent.max_iterations 必须 >= 1")

    if int(agent.get("max_parallel_tools", 0)) < 1:
        errors.append("agent.max_parallel_tools 必须 >= 1")

    chunk_size = int(rag.get("chunk_size", 0))
    overlap = int(rag.get("chunk_overlap", 0))

    if chunk_size < 100:
        errors.append("rag.chunk_size 不能太小")

    if overlap < 0 or overlap >= chunk_size:
        errors.append("rag.chunk_overlap 必须 >= 0 且小于 chunk_size")

    web = config.get("web", {})
    if int(web.get("default_max_results", 0)) < 1:
        errors.append("web.default_max_results 必须 >= 1")
    if int(web.get("max_results", 0)) < int(web.get("default_max_results", 1)):
        errors.append("web.max_results 不能小于 default_max_results")
    if int(web.get("max_page_chars", 0)) < 1000:
        errors.append("web.max_page_chars 不能小于 1000")

    evaluation = config.get("evaluation", {})
    pass_score = float(evaluation.get("pass_score", 80))
    judge_weight = float(evaluation.get("judge_weight", 0.30))
    if pass_score < 0 or pass_score > 100:
        errors.append("evaluation.pass_score 必须在 0~100 之间")
    if judge_weight < 0 or judge_weight > 1:
        errors.append("evaluation.judge_weight 必须在 0~1 之间")

    return errors


def load_runtime_config(force_reload: bool = False) -> dict:
    global _cached_config
    global _cached_mtime_ns

    with _lock:
        try:
            mtime_ns = CONFIG_PATH.stat().st_mtime_ns
        except FileNotFoundError:
            mtime_ns = None

        if (
            not force_reload
            and _cached_config is not None
            and _cached_mtime_ns == mtime_ns
        ):
            return copy.deepcopy(_cached_config)

        file_config: dict = {}

        if CONFIG_PATH.exists():
            try:
                file_config = json.loads(
                    CONFIG_PATH.read_text(
                        encoding="utf-8",
                    )
                )
            except (OSError, json.JSONDecodeError):
                file_config = {}

        config = _deep_merge(
            _DEFAULT_CONFIG,
            file_config,
        )
        config = _apply_env_overrides(config)

        errors = _validate(config)
        config["_meta"] = {
            "config_path": str(CONFIG_PATH),
            "validation_errors": errors,
            "environment_overrides": [
                env_name
                for env_name in _ENV_OVERRIDES
                if os.getenv(env_name) is not None
            ],
        }

        _cached_config = copy.deepcopy(config)
        _cached_mtime_ns = mtime_ns

        return copy.deepcopy(config)


def reload_runtime_config() -> dict:
    return load_runtime_config(
        force_reload=True,
    )


def get_runtime_config() -> dict:
    return load_runtime_config()


def get_provider_settings(
    provider_name: str,
) -> dict:
    config = get_runtime_config()
    provider_name = str(
        provider_name
    ).strip().lower()

    providers = config.get(
        "providers",
        {},
    )

    settings = copy.deepcopy(
        providers.get(
            provider_name,
            {},
        )
    )

    # 兼容用户仍在使用 v1.12 runtime.json 的情况。
    if provider_name == "ollama":
        legacy_model = config.get(
            "model",
            {},
        )
        for key in (
            "base_url",
            "connect_timeout_seconds",
            "read_timeout_seconds",
        ):
            if (
                key not in settings
                and key in legacy_model
            ):
                settings[key] = legacy_model[key]

    return settings


def get_model_settings() -> dict:
    """
    返回模型层的统一设置。

    v2.0 以后业务代码应优先通过 model_providers factory 使用模型；
    这个函数保留给 UI / 兼容代码读取配置摘要。
    """

    config = get_runtime_config()
    model = config["model"]

    chat_provider = str(
        model.get("chat_provider")
        or model.get("provider")
        or "ollama"
    ).lower()
    embedding_provider = str(
        model.get("embedding_provider")
        or model.get("provider")
        or "ollama"
    ).lower()

    chat_provider_settings = (
        get_provider_settings(
            chat_provider
        )
    )
    embedding_provider_settings = (
        get_provider_settings(
            embedding_provider
        )
    )

    result = {
        **model,
        "chat_provider": chat_provider,
        "embedding_provider": embedding_provider,
        "chat_provider_settings": chat_provider_settings,
        "embedding_provider_settings": embedding_provider_settings,
    }

    # 兼容旧 UI：当 chat provider 是 Ollama 时继续暴露这些派生地址。
    if chat_provider == "ollama":
        base_url = str(
            chat_provider_settings.get(
                "base_url",
                "http://127.0.0.1:11434",
            )
        ).rstrip("/")
        result.update(
            {
                "base_url": base_url,
                "chat_url": base_url + "/api/chat",
                "tags_url": base_url + "/api/tags",
                "timeout": (
                    int(
                        chat_provider_settings.get(
                            "connect_timeout_seconds",
                            10,
                        )
                    ),
                    int(
                        chat_provider_settings.get(
                            "read_timeout_seconds",
                            600,
                        )
                    ),
                ),
            }
        )

    if embedding_provider == "ollama":
        embed_base_url = str(
            embedding_provider_settings.get(
                "base_url",
                "http://127.0.0.1:11434",
            )
        ).rstrip("/")
        result["embed_url"] = (
            embed_base_url + "/api/embed"
        )

    return result


def get_app_version() -> str:
    return str(
        get_runtime_config()["app"]["version"]
    )
