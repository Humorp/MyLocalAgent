# ========================================
# MyLocalAgent v2.1
# Model Provider Factory
# ========================================

from __future__ import annotations

import json
from threading import RLock

from backend.model_providers.base import (
    ModelProvider,
    ModelProviderError,
)
from backend.model_providers.ollama_provider import (
    OllamaProvider,
)
from backend.runtime_config import (
    get_runtime_config,
)


_lock = RLock()
_provider_cache: dict[
    str,
    tuple[str, ModelProvider],
] = {}


def _provider_name_for(kind: str) -> str:
    config = get_runtime_config()
    model = config.get("model", {})

    key = (
        "embedding_provider"
        if kind == "embedding"
        else "chat_provider"
    )

    return str(
        model.get(key)
        or model.get("provider")
        or "ollama"
    ).strip().lower()


def _model_name_for(kind: str) -> str:
    model = get_runtime_config().get(
        "model",
        {},
    )

    key = (
        "embedding_model"
        if kind == "embedding"
        else "chat_model"
    )

    return str(model.get(key, ""))


def _provider_config(
    provider_name: str,
) -> dict:
    config = get_runtime_config()

    providers = config.get(
        "providers",
        {},
    )

    provider_config = dict(
        providers.get(
            provider_name,
            {},
        )
    )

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
                key not in provider_config
                and key in legacy_model
            ):
                provider_config[key] = (
                    legacy_model[key]
                )

    return provider_config


def _cache_signature(
    kind: str,
    provider_name: str,
    provider_config: dict,
) -> str:
    payload = {
        "kind": kind,
        "provider": provider_name,
        "provider_config": provider_config,
        "chat_model": _model_name_for(
            "chat"
        ),
        "embedding_model": _model_name_for(
            "embedding"
        ),
    }

    return json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )


def _build_provider(
    provider_name: str,
    provider_config: dict,
) -> ModelProvider:
    common = {
        "config": provider_config,
        "chat_model": _model_name_for(
            "chat"
        ),
        "embedding_model": _model_name_for(
            "embedding"
        ),
    }

    if provider_name == "ollama":
        return OllamaProvider(
            **common
        )

    if provider_name == "llama_cpp":
        # 延迟 import：未安装 llama-cpp-python 时，
        # Ollama / RAG 等其他模块仍然可以正常加载。
        from backend.model_providers.llama_cpp_provider import (
            LlamaCppProvider,
        )

        return LlamaCppProvider(
            **common
        )

    raise ModelProviderError(
        "尚未实现 Provider："
        f"{provider_name}"
    )


def get_model_provider(
    kind: str = "chat",
) -> ModelProvider:
    if kind not in (
        "chat",
        "embedding",
    ):
        raise ValueError(
            "kind 只能是 chat 或 embedding"
        )

    provider_name = _provider_name_for(
        kind
    )
    provider_config = _provider_config(
        provider_name
    )
    signature = _cache_signature(
        kind,
        provider_name,
        provider_config,
    )

    with _lock:
        cached = _provider_cache.get(
            kind
        )

        if (
            cached is not None
            and cached[0] == signature
        ):
            return cached[1]

        provider = _build_provider(
            provider_name,
            provider_config,
        )

        _provider_cache[kind] = (
            signature,
            provider,
        )

        return provider


def get_chat_provider() -> ModelProvider:
    return get_model_provider("chat")


def get_embedding_provider() -> ModelProvider:
    return get_model_provider(
        "embedding"
    )


def reset_provider_cache() -> None:
    with _lock:
        _provider_cache.clear()


def get_provider_summary() -> dict:
    chat = get_chat_provider()
    embedding = get_embedding_provider()

    return {
        "chat": chat.describe(),
        "embedding": embedding.describe(),
    }
