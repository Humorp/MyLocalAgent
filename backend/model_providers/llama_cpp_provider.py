# ========================================
# MyLocalAgent v2.1
# Direct llama.cpp Provider
# ========================================

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from threading import RLock
from typing import Iterable

from backend.message_protocol import (
    normalize_message,
    new_tool_call_id,
)
from backend.message_protocol import (
    normalize_tool_call,
    to_openai_messages,
)
from backend.model_providers.base import (
    ModelProvider,
    ModelProviderError,
)
from backend.model_providers.ollama_store import (
    resolve_ollama_model_blob,
)


def _split_reasoning_text(text: str) -> tuple[str, str]:
    """
    把部分 GGUF / chat template 直接混进 content 的思考文本拆出来。

    常见形式：
        <think>...reasoning...</think>最终回答
    也兼容只保留 </think> 结束标记的情况。
    """

    raw = str(text or "")
    if not raw:
        return "", ""

    # 取最后一个 </think>，避免模型在 reasoning 里提到标签本身。
    lower = raw.lower()
    end_tag = "</think>"
    end_index = lower.rfind(end_tag)

    if end_index >= 0:
        reasoning = raw[:end_index]
        visible = raw[end_index + len(end_tag):]

        # 如果开头还有 <think>，一起剥掉。
        reasoning = re.sub(
            r"^\s*<think>\s*",
            "",
            reasoning,
            flags=re.IGNORECASE,
        )
        return reasoning.strip(), visible.strip()

    # 只有完整 <think>...</think> 才做拆分；没有标签时不要猜。
    match = re.search(
        r"<think>(.*?)</think>",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if match:
        reasoning = match.group(1).strip()
        visible = (raw[:match.start()] + raw[match.end():]).strip()
        return reasoning, visible

    return "", raw.strip()


def _parse_textual_tool_calls(text: str) -> tuple[str, list[dict]]:
    """
    兼容某些 Qwen GGUF chat template 把 Tool Call 输出成文本标记，
    而 llama-cpp-python 没有把它解析成 message.tool_calls 的情况。

    支持两类常见形式：
      1) <tool_call>{"name": "calculator", "arguments": {...}}</tool_call>
      2) <tool_call><function=calculator><parameter=expression>1+1</parameter>...</function></tool_call>

    返回：
        (去掉 tool_call 标记后的可见文本, canonical tool_calls)
    """

    raw = str(text or "")
    calls: list[dict] = []

    blocks = list(
        re.finditer(
            r"<tool_call>(.*?)</tool_call>",
            raw,
            flags=re.IGNORECASE | re.DOTALL,
        )
    )

    for block in blocks:
        body = block.group(1).strip()
        parsed = None

        # JSON tool-call 形式。
        try:
            obj = json.loads(body)
            if isinstance(obj, dict):
                name = (
                    obj.get("name")
                    or (obj.get("function") or {}).get("name")
                )
                arguments = (
                    obj.get("arguments")
                    or (obj.get("function") or {}).get("arguments")
                    or {}
                )
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        arguments = {}
                if name and isinstance(arguments, dict):
                    parsed = {
                        "id": obj.get("id") or new_tool_call_id(),
                        "type": "function",
                        "function": {
                            "name": str(name),
                            "arguments": arguments,
                        },
                    }
        except json.JSONDecodeError:
            pass

        # Qwen 某些模板输出的 XML-ish function/parameter 形式。
        if parsed is None:
            function_match = re.search(
                r"<function=([^>]+)>(.*?)</function>",
                body,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if function_match:
                name = function_match.group(1).strip()
                function_body = function_match.group(2)
                arguments = {}

                for param in re.finditer(
                    r"<parameter=([^>]+)>(.*?)</parameter>",
                    function_body,
                    flags=re.IGNORECASE | re.DOTALL,
                ):
                    key = param.group(1).strip()
                    value = param.group(2).strip()

                    # 尝试把 JSON / 数值 / bool 恢复成真实类型；失败则保留字符串。
                    try:
                        value = json.loads(value)
                    except (json.JSONDecodeError, TypeError):
                        pass

                    arguments[key] = value

                if name:
                    parsed = {
                        "id": new_tool_call_id(),
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": arguments,
                        },
                    }

        if parsed is not None:
            calls.append(normalize_tool_call(parsed))

    cleaned = re.sub(
        r"<tool_call>.*?</tool_call>",
        "",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    ).strip()

    return cleaned, calls


# 这里故意不在模块 import 时导入 llama_cpp。
# 这样没安装 llama-cpp-python 时，项目其余模块仍能加载，
# Health Check 会给出明确错误，而不是整个 Streamlit 直接崩掉。


class LlamaCppProvider(ModelProvider):
    provider_name = "llama_cpp"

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

        self._lock = RLock()
        self._llm = None

        self.model_path = self._resolve_model_path()
        self.n_ctx = int(
            config.get("n_ctx", 32768)
        )
        self.n_gpu_layers = int(
            config.get("n_gpu_layers", -1)
        )
        self.n_batch = int(
            config.get("n_batch", 512)
        )
        self.n_threads = int(
            config.get(
                "n_threads",
                max(
                    1,
                    (os.cpu_count() or 8) // 2,
                ),
            )
        )
        self.flash_attn = bool(
            config.get("flash_attn", True)
        )
        self.offload_kqv = bool(
            config.get("offload_kqv", True)
        )
        self.verbose = bool(
            config.get("verbose", False)
        )
        self.chat_format = (
            str(config.get("chat_format"))
            if config.get("chat_format")
            else None
        )

        self.temperature = float(
            config.get("temperature", 0.6)
        )
        self.top_p = float(
            config.get("top_p", 0.95)
        )
        self.top_k = int(
            config.get("top_k", 20)
        )
        self.min_p = float(
            config.get("min_p", 0.0)
        )
        self.repeat_penalty = float(
            config.get(
                "repeat_penalty",
                1.05,
            )
        )
        self.max_tokens = int(
            config.get("max_tokens", 4096)
        )

    def _resolve_model_path(self) -> Path:
        env_path = os.getenv(
            "MYLOCALAGENT_GGUF_PATH"
        )

        configured = str(
            self.config.get(
                "model_path",
                "auto_ollama",
            )
        )

        if env_path:
            path = Path(
                os.path.expandvars(
                    os.path.expanduser(
                        env_path
                    )
                )
            )
        elif configured.lower() not in {
            "auto_ollama",
            "auto",
            "",
        }:
            path = Path(
                os.path.expandvars(
                    os.path.expanduser(
                        configured
                    )
                )
            )
        else:
            path = resolve_ollama_model_blob(
                model_name=str(
                    self.config.get(
                        "ollama_model",
                        self.chat_model,
                    )
                ),
                models_dir=self.config.get(
                    "ollama_models_dir"
                ),
            )

        if not path.exists():
            raise FileNotFoundError(
                f"GGUF 文件不存在：{path}"
            )

        return path

    def _import_llama(self):
        try:
            from llama_cpp import Llama
        except ImportError as exc:
            raise ModelProviderError(
                "尚未安装 llama-cpp-python。"
                "请先运行 scripts/install_llama_cpp_cuda.ps1。"
            ) from exc

        return Llama

    def _get_llm(self):
        with self._lock:
            if self._llm is not None:
                return self._llm

            Llama = self._import_llama()

            kwargs = {
                "model_path": str(
                    self.model_path
                ),
                "n_ctx": self.n_ctx,
                "n_gpu_layers": (
                    self.n_gpu_layers
                ),
                "n_batch": self.n_batch,
                "n_threads": self.n_threads,
                "flash_attn": self.flash_attn,
                "offload_kqv": (
                    self.offload_kqv
                ),
                "verbose": self.verbose,
            }

            # None 时让 llama-cpp-python 优先读取 GGUF 内嵌 chat template。
            if self.chat_format:
                kwargs["chat_format"] = (
                    self.chat_format
                )

            try:
                self._llm = Llama(
                    **kwargs
                )
            except Exception as exc:
                raise ModelProviderError(
                    "llama.cpp 加载 GGUF 失败："
                    f"{exc}"
                ) from exc

            return self._llm

    def preload(self) -> dict:
        """显式预热 Direct llama.cpp Provider，避免首条消息静默承担模型加载。"""
        started = __import__("time").perf_counter()
        self._get_llm()
        elapsed_ms = (__import__("time").perf_counter() - started) * 1000
        return {
            "ok": True,
            "provider": self.provider_name,
            "model_path": str(self.model_path),
            "load_ms": round(elapsed_ms, 2),
        }

    def _completion_kwargs(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
        stream: bool = False,
    ) -> dict:
        kwargs = {
            "messages": to_openai_messages(
                messages
            ),
            "stream": stream,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            "min_p": self.min_p,
            "repeat_penalty": (
                self.repeat_penalty
            ),
            "max_tokens": self.max_tokens,
        }

        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        # llama-cpp-python 的 chat handler 接口允许附加 kwargs；
        # 对支持 enable_thinking 的 Qwen 模板，这一项会被模板利用。
        # 如果当前 GGUF / handler 不识别，会被忽略或回退到模板默认行为。
        kwargs["chat_template_kwargs"] = {
            "enable_thinking": bool(
                thinking
            )
        }

        return kwargs

    def chat(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
    ) -> dict:
        llm = self._get_llm()

        try:
            response = llm.create_chat_completion(
                **self._completion_kwargs(
                    messages=messages,
                    tools=tools,
                    thinking=thinking,
                    stream=False,
                )
            )
        except TypeError:
            # 某些 llama-cpp-python 版本尚未把 chat_template_kwargs
            # 暴露到高层调用；自动移除后重试，避免版本差异导致崩溃。
            kwargs = self._completion_kwargs(
                messages=messages,
                tools=tools,
                thinking=thinking,
                stream=False,
            )
            kwargs.pop(
                "chat_template_kwargs",
                None,
            )
            response = llm.create_chat_completion(
                **kwargs
            )
        except Exception as exc:
            raise ModelProviderError(
                f"llama.cpp chat 调用失败：{exc}"
            ) from exc

        choices = response.get(
            "choices"
        ) or []

        if not choices:
            raise ModelProviderError(
                "llama.cpp 没有返回 choices。"
            )

        message = choices[0].get(
            "message"
        ) or {}

        return self._normalize_assistant(
            message
        )

    def _normalize_assistant(
        self,
        message: dict,
    ) -> dict:
        raw_content = message.get(
            "content",
            "",
        ) or ""

        tag_reasoning, visible_content = _split_reasoning_text(
            str(raw_content)
        )
        cleaned_content, textual_tool_calls = _parse_textual_tool_calls(
            visible_content
        )

        normalized = {
            "role": "assistant",
            "content": cleaned_content,
        }

        native_tool_calls = message.get(
            "tool_calls"
        ) or []

        tool_calls = (
            [normalize_tool_call(item) for item in native_tool_calls]
            if native_tool_calls
            else textual_tool_calls
        )

        if tool_calls:
            normalized["tool_calls"] = tool_calls

        reasoning = (
            message.get("reasoning_content")
            or message.get("reasoning")
            or message.get("thinking")
            or tag_reasoning
        )
        if reasoning:
            normalized["thinking"] = str(
                reasoning
            )

        return normalize_message(
            normalized
        )

    def stream_chat(
        self,
        messages: list,
        tools=None,
        thinking: bool = False,
        max_retries: int = 2,
    ) -> Iterable[dict]:
        """
        llama.cpp 流式适配。

        v2.1.1 为了可靠处理两类 GGUF 差异：
        - reasoning 被直接混入 content；
        - Tool Call 被模板输出成 <tool_call> 文本；

        Direct llama.cpp 分支先完整缓冲一轮模型输出，再转换成
        MyLocalAgent 的 thinking/content/tool_calls 统一事件。
        日常默认 Provider 已切回 Ollama，因此这里优先保证协议正确性。
        """

        del max_retries  # 本地进程调用不做网络重试。

        llm = self._get_llm()

        kwargs = self._completion_kwargs(
            messages=messages,
            tools=tools,
            thinking=thinking,
            stream=True,
        )

        try:
            try:
                stream = llm.create_chat_completion(
                    **kwargs
                )
            except TypeError:
                kwargs.pop(
                    "chat_template_kwargs",
                    None,
                )
                stream = llm.create_chat_completion(
                    **kwargs
                )

            raw_content_parts: list[str] = []
            reasoning_parts: list[str] = []
            tool_buffers: dict[int, dict] = {}

            for chunk in stream:
                choices = chunk.get(
                    "choices"
                ) or []
                if not choices:
                    continue

                choice = choices[0]
                delta = choice.get(
                    "delta"
                ) or {}

                reasoning = (
                    delta.get("reasoning_content")
                    or delta.get("reasoning")
                    or delta.get("thinking")
                )
                if reasoning:
                    reasoning_parts.append(str(reasoning))

                content = delta.get("content")
                if content:
                    raw_content_parts.append(str(content))

                for tool_call in (delta.get("tool_calls") or []):
                    index = int(tool_call.get("index", 0))
                    buffer = tool_buffers.setdefault(
                        index,
                        {
                            "id": None,
                            "name": "",
                            "arguments": "",
                        },
                    )

                    if tool_call.get("id"):
                        buffer["id"] = tool_call["id"]

                    function = tool_call.get("function") or {}
                    if function.get("name"):
                        buffer["name"] += str(function["name"])

                    arguments_piece = function.get("arguments")
                    if arguments_piece:
                        if isinstance(arguments_piece, str):
                            buffer["arguments"] += arguments_piece
                        else:
                            buffer["arguments"] = json.dumps(
                                arguments_piece,
                                ensure_ascii=False,
                            )

            native_tool_calls = []
            if tool_buffers:
                for index in sorted(tool_buffers):
                    buffer = tool_buffers[index]
                    native_tool_calls.append(
                        normalize_tool_call(
                            {
                                "id": buffer["id"],
                                "type": "function",
                                "function": {
                                    "name": buffer["name"],
                                    "arguments": buffer["arguments"],
                                },
                            }
                        )
                    )

            raw_content = "".join(raw_content_parts)
            tag_reasoning, visible_content = _split_reasoning_text(raw_content)
            cleaned_content, textual_tool_calls = _parse_textual_tool_calls(
                visible_content
            )

            final_reasoning = "".join(reasoning_parts).strip() or tag_reasoning
            if thinking and final_reasoning:
                yield {
                    "type": "thinking",
                    "content": final_reasoning,
                }

            final_tool_calls = native_tool_calls or textual_tool_calls
            if final_tool_calls:
                yield {
                    "type": "tool_calls",
                    "tool_calls": final_tool_calls,
                }
                return

            if cleaned_content:
                yield {
                    "type": "content",
                    "content": cleaned_content,
                }

        except Exception as exc:
            raise ModelProviderError(
                "llama.cpp 流式调用失败："
                f"{exc}"
            ) from exc

    def embed(
        self,
        texts: list[str],
        model: str | None = None,
    ) -> list[list[float]]:
        del texts, model
        raise ModelProviderError(
            "v2.1 的 llama_cpp Provider 暂只负责 Chat。"
            "Embedding 继续使用 Ollama Provider。"
        )

    def list_models(self) -> list[str]:
        return [
            self.chat_model
        ]

    def health(self) -> dict:
        try:
            path = self.model_path

            return {
                "ok": path.exists(),
                "status": (
                    "ready"
                    if path.exists()
                    else "missing_model"
                ),
                "provider": self.provider_name,
                "chat_model": self.chat_model,
                "model_path": str(path),
                "model_size_gb": round(
                    path.stat().st_size
                    / (1024 ** 3),
                    2,
                ),
                "loaded": (
                    self._llm is not None
                ),
                "n_ctx": self.n_ctx,
                "n_gpu_layers": (
                    self.n_gpu_layers
                ),
                "flash_attn": self.flash_attn,
            }
        except Exception as exc:
            return {
                "ok": False,
                "status": "error",
                "provider": self.provider_name,
                "error": str(exc),
            }

    def describe(self) -> dict:
        info = super().describe()
        info.update(
            {
                "model_path": str(
                    self.model_path
                ),
                "n_ctx": self.n_ctx,
                "n_gpu_layers": (
                    self.n_gpu_layers
                ),
                "n_batch": self.n_batch,
                "n_threads": self.n_threads,
                "flash_attn": (
                    self.flash_attn
                ),
                "offload_kqv": (
                    self.offload_kqv
                ),
                "chat_format": (
                    self.chat_format
                    or "GGUF metadata"
                ),
                "supports_embeddings": False,
            }
        )
        return info
