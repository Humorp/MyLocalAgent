# ========================================
# MyLocalAgent v2.0
# Ollama Model Provider
# ========================================

from __future__ import annotations

import json
import time
from typing import Iterable

import requests

from backend.model_providers.base import (
    ModelProvider,
    ModelProviderError,
)
from backend.message_protocol import (
    normalize_message,
    normalize_tool_call,
    to_ollama_messages,
)


class OllamaProvider(ModelProvider):
    provider_name = "ollama"

    def __init__(
        self,
        config: dict,
        chat_model: str,
        embedding_model: str,
    ):
        super().__init__(
            config=config,
            chat_model=chat_model,
            embedding_model=embedding_model,
        )

        self.base_url = str(
            config.get(
                "base_url",
                "http://127.0.0.1:11434",
            )
        ).rstrip("/")

        connect_timeout = int(
            config.get(
                "connect_timeout_seconds",
                10,
            )
        )
        read_timeout = int(
            config.get(
                "read_timeout_seconds",
                600,
            )
        )

        self.timeout = (
            connect_timeout,
            read_timeout,
        )

        self.chat_url = (
            self.base_url + "/api/chat"
        )
        self.embed_url = (
            self.base_url + "/api/embed"
        )
        self.tags_url = (
            self.base_url + "/api/tags"
        )

    def _build_chat_payload(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
        stream: bool = False,
    ) -> dict:
        payload = {
            "model": self.chat_model,
            "messages": to_ollama_messages(messages),
            "stream": stream,
            "think": thinking,
        }

        if tools is not None:
            payload["tools"] = tools

        return payload

    def chat(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
    ) -> dict:
        payload = self._build_chat_payload(
            messages=messages,
            tools=tools,
            thinking=thinking,
            stream=False,
        )

        try:
            response = requests.post(
                self.chat_url,
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise ModelProviderError(
                f"Ollama chat 请求失败：{exc}"
            ) from exc

        if "error" in data:
            raise ModelProviderError(
                str(data["error"])
            )

        message = data.get("message")

        if not isinstance(message, dict):
            raise ModelProviderError(
                "Ollama /api/chat 没有返回有效 message。"
            )

        return normalize_message(message)

    def _open_stream(
        self,
        payload: dict,
        max_retries: int,
    ):
        last_error = None

        for attempt in range(
            max_retries + 1
        ):
            try:
                response = requests.post(
                    self.chat_url,
                    json=payload,
                    stream=True,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                return response

            except requests.RequestException as exc:
                last_error = exc

                if attempt < max_retries:
                    time.sleep(attempt + 1)

        raise ModelProviderError(
            "Ollama 流式请求失败，"
            f"已重试 {max_retries} 次："
            f"{last_error}"
        )

    def stream_chat(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
        max_retries: int = 2,
    ) -> Iterable[dict]:
        payload = self._build_chat_payload(
            messages=messages,
            tools=tools,
            thinking=thinking,
            stream=True,
        )

        response = self._open_stream(
            payload,
            max_retries=max_retries,
        )

        with response:
            for line in response.iter_lines():
                if not line:
                    continue

                try:
                    data = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ModelProviderError(
                        "Ollama 流式响应包含非法 JSON。"
                    ) from exc

                if "error" in data:
                    raise ModelProviderError(
                        str(data["error"])
                    )

                message = data.get(
                    "message",
                    {},
                )

                thinking_chunk = message.get(
                    "thinking",
                    "",
                )
                if thinking_chunk:
                    yield {
                        "type": "thinking",
                        "content": thinking_chunk,
                    }

                content_chunk = message.get(
                    "content",
                    "",
                )
                if content_chunk:
                    yield {
                        "type": "content",
                        "content": content_chunk,
                    }

                tool_calls = (
                    message.get("tool_calls")
                    or []
                )
                if tool_calls:
                    yield {
                        "type": "tool_calls",
                        "tool_calls": [
                            normalize_tool_call(item)
                            for item in tool_calls
                        ],
                    }

    def embed(
        self,
        texts: list[str],
        model: str | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []

        embedding_model = (
            model
            or self.embedding_model
        )

        try:
            response = requests.post(
                self.embed_url,
                json={
                    "model": embedding_model,
                    "input": texts,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise ModelProviderError(
                f"Ollama embedding 请求失败：{exc}"
            ) from exc

        if "error" in data:
            raise ModelProviderError(
                str(data["error"])
            )

        embeddings = data.get(
            "embeddings"
        )

        if not embeddings:
            raise ModelProviderError(
                "Ollama /api/embed 没有返回 embeddings。"
            )

        if len(embeddings) != len(texts):
            raise ModelProviderError(
                "Embedding 数量与输入文本数量不一致。"
            )

        return embeddings

    def list_models(self) -> list[str]:
        try:
            response = requests.get(
                self.tags_url,
                timeout=self.timeout[0],
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise ModelProviderError(
                f"Ollama 模型列表请求失败：{exc}"
            ) from exc

        return [
            item.get("name")
            for item in data.get(
                "models",
                [],
            )
            if item.get("name")
        ]

    def health(self) -> dict:
        try:
            models = self.list_models()

            return {
                "ok": True,
                "status": "online",
                "provider": self.provider_name,
                "endpoint": self.base_url,
                "chat_model": self.chat_model,
                "embedding_model": self.embedding_model,
                "chat_model_present": (
                    self.chat_model in models
                ),
                "embedding_model_present": (
                    self.embedding_model in models
                ),
                "models": models,
            }

        except Exception as exc:
            return {
                "ok": False,
                "status": "offline",
                "provider": self.provider_name,
                "endpoint": self.base_url,
                "error": str(exc),
            }

    def describe(self) -> dict:
        info = super().describe()
        info.update(
            {
                "base_url": self.base_url,
                "chat_endpoint": self.chat_url,
                "embedding_endpoint": self.embed_url,
            }
        )
        return info
