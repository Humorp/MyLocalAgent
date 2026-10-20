# ========================================
# MyLocalAgent v2.1
# Canonical Conversation Message Protocol
# ========================================

from __future__ import annotations

import json
import uuid
from copy import deepcopy


VALID_ROLES = {
    "system",
    "user",
    "assistant",
    "tool",
}


def new_tool_call_id() -> str:
    return "call_" + uuid.uuid4().hex[:16]


def normalize_tool_call(tool_call: dict) -> dict:
    """
    统一一条模型 Tool Call。

    MyLocalAgent 内部固定表示：
    {
        "id": "call_xxx",
        "type": "function",
        "function": {
            "name": "calculator",
            "arguments": {"expression": "1+1"}
        }
    }
    """

    tool_call = dict(tool_call or {})
    function_data = dict(
        tool_call.get("function") or {}
    )

    name = str(
        function_data.get("name") or ""
    )

    arguments = function_data.get(
        "arguments",
        {},
    )

    if isinstance(arguments, str):
        try:
            arguments = json.loads(
                arguments
            )
        except json.JSONDecodeError:
            arguments = {}

    if not isinstance(arguments, dict):
        arguments = {}

    return {
        "id": str(
            tool_call.get("id")
            or new_tool_call_id()
        ),
        "type": "function",
        "function": {
            "name": name,
            "arguments": arguments,
        },
    }


def normalize_message(message: dict) -> dict:
    """把任意 Provider / 历史消息整理成内部统一协议。"""

    message = dict(message or {})
    role = str(
        message.get("role") or "assistant"
    ).lower()

    if role not in VALID_ROLES:
        role = "assistant"

    normalized = {
        "role": role,
        "content": message.get(
            "content",
            "",
        ) or "",
    }

    if role == "assistant":
        tool_calls = message.get(
            "tool_calls"
        ) or []

        if tool_calls:
            normalized["tool_calls"] = [
                normalize_tool_call(item)
                for item in tool_calls
            ]

        thinking = message.get(
            "thinking"
        )
        if thinking:
            normalized["thinking"] = str(
                thinking
            )

    if role == "tool":
        tool_name = (
            message.get("name")
            or message.get("tool_name")
            or ""
        )
        tool_call_id = message.get(
            "tool_call_id"
        )

        if tool_name:
            normalized["name"] = str(
                tool_name
            )

        if tool_call_id:
            normalized["tool_call_id"] = str(
                tool_call_id
            )

    return normalized


def normalize_messages(messages: list) -> list:
    return [
        normalize_message(message)
        for message in (messages or [])
    ]


def make_system_message(content: str) -> dict:
    return {
        "role": "system",
        "content": str(content),
    }


def make_user_message(content: str) -> dict:
    return {
        "role": "user",
        "content": str(content),
    }


def make_assistant_message(
    content: str = "",
    tool_calls=None,
    thinking: str | None = None,
) -> dict:
    message = {
        "role": "assistant",
        "content": str(content or ""),
    }

    if tool_calls:
        message["tool_calls"] = [
            normalize_tool_call(item)
            for item in tool_calls
        ]

    if thinking:
        message["thinking"] = str(
            thinking
        )

    return message


def make_tool_message(
    tool_name: str,
    result,
    tool_call_id: str | None = None,
) -> dict:
    if isinstance(result, str):
        content = result
    else:
        content = json.dumps(
            result,
            ensure_ascii=False,
        )

    message = {
        "role": "tool",
        "name": str(tool_name),
        "content": content,
    }

    if tool_call_id:
        message["tool_call_id"] = str(
            tool_call_id
        )

    return message


def to_ollama_messages(messages: list) -> list:
    """
    内部协议 -> Ollama /api/chat 消息格式。

    Ollama 对 tool result 历史主要使用 tool_name；
    同时保留 tool_call_id 以便新版本后端可以利用。
    """

    output = []

    for message in normalize_messages(
        messages
    ):
        role = message["role"]

        converted = {
            "role": role,
            "content": message.get(
                "content",
                "",
            ),
        }

        if role == "assistant" and message.get(
            "tool_calls"
        ):
            converted["tool_calls"] = []

            for tool_call in message[
                "tool_calls"
            ]:
                converted["tool_calls"].append(
                    {
                        "id": tool_call[
                            "id"
                        ],
                        "type": "function",
                        "function": {
                            "name": tool_call[
                                "function"
                            ]["name"],
                            "arguments": deepcopy(
                                tool_call[
                                    "function"
                                ]["arguments"]
                            ),
                        },
                    }
                )

        if role == "tool":
            if message.get("name"):
                converted["tool_name"] = (
                    message["name"]
                )

            if message.get(
                "tool_call_id"
            ):
                converted["tool_call_id"] = (
                    message[
                        "tool_call_id"
                    ]
                )

        output.append(converted)

    return output


def to_openai_messages(messages: list) -> list:
    """
    内部协议 -> OpenAI-compatible Chat Messages。

    llama-cpp-python 的 create_chat_completion 使用这一类消息结构。
    assistant.tool_calls.function.arguments 按兼容格式序列化成 JSON 字符串。
    """

    output = []

    for message in normalize_messages(
        messages
    ):
        role = message["role"]

        converted = {
            "role": role,
            "content": message.get(
                "content",
                "",
            ),
        }

        if role == "assistant" and message.get(
            "tool_calls"
        ):
            converted["tool_calls"] = []

            for tool_call in message[
                "tool_calls"
            ]:
                converted["tool_calls"].append(
                    {
                        "id": tool_call[
                            "id"
                        ],
                        "type": "function",
                        "function": {
                            "name": tool_call[
                                "function"
                            ]["name"],
                            "arguments": json.dumps(
                                tool_call[
                                    "function"
                                ]["arguments"],
                                ensure_ascii=False,
                            ),
                        },
                    }
                )

        if role == "tool":
            # OpenAI-compatible tool response 通过 tool_call_id
            # 和前一条 assistant tool_call 配对。
            if message.get("tool_call_id"):
                converted["tool_call_id"] = (
                    message[
                        "tool_call_id"
                    ]
                )

            if message.get("name"):
                converted["name"] = (
                    message["name"]
                )

        output.append(converted)

    return output
