# ========================================
# MyLocalAgent v2.0
# Model Provider Base Interface
# ========================================

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterable


class ModelProviderError(RuntimeError):
    """统一的模型 Provider 运行时错误。"""


class ModelProvider(ABC):
    """
    所有模型后端都要遵守的统一接口。

    Agent / Workflow / Multi-Agent / RAG 以后只依赖这个接口，
    不再直接依赖 Ollama 的 HTTP API 细节。
    """

    provider_name = "base"

    def __init__(
        self,
        config: dict,
        chat_model: str,
        embedding_model: str,
    ):
        self.config = dict(config or {})
        self.chat_model = str(chat_model or "")
        self.embedding_model = str(embedding_model or "")

    @abstractmethod
    def chat(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
    ) -> dict:
        """非流式聊天；返回统一 assistant message 字典。"""

    @abstractmethod
    def stream_chat(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
        max_retries: int = 2,
    ) -> Iterable[dict]:
        """
        流式聊天。

        Provider 必须把自己的原始协议转换为统一事件：
        - {"type": "thinking", "content": "..."}
        - {"type": "content", "content": "..."}
        - {"type": "tool_calls", "tool_calls": [...]}
        """

    @abstractmethod
    def embed(
        self,
        texts: list[str],
        model: str | None = None,
    ) -> list[list[float]]:
        """把文本批量转换成向量。"""

    @abstractmethod
    def list_models(self) -> list[str]:
        """返回当前 Provider 可用模型名称。"""

    @abstractmethod
    def health(self) -> dict:
        """返回 Provider 健康状态。"""

    def describe(self) -> dict:
        return {
            "provider": self.provider_name,
            "chat_model": self.chat_model,
            "embedding_model": self.embedding_model,
            "supports_tools": True,
            "supports_streaming": True,
            "supports_embeddings": True,
        }
