# ========================================
# MyLocalAgent v1.0
# 自己实现 Agent Loop
# ========================================

# json：
# 用于 Python 字典和 JSON 字符串之间转换。
import json

# time：
# 用来计算工具实际执行耗时。
import time

# requests：
# 用 HTTP 请求调用本地 Ollama API。
import requests


# 从我们刚刚写好的 Tool Registry 中导入：
#
# TOOL_SCHEMAS：
#   给 Qwen 看的“工具说明书”
#
# execute_tool：
#   真正执行 Python 工具
from backend.tools.registry import (
    TOOL_SCHEMAS,
)

from backend.tool_runtime import (
    execute_tool_with_policy,
)


# ========================================
# 1. 模型配置
# ========================================

OLLAMA_URL = (
    "http://127.0.0.1:11434/api/chat"
)

MODEL_NAME = "qwen38-agent:latest"


# ========================================
# 2. Agent System Prompt
# ========================================

SYSTEM_PROMPT = """
You are MyLocalAgent, a local AI agent.

You have access to external tools.

Rules:
1. Use tools when they are necessary.
2. Do not fabricate tool results.
3. If a tool returns an error, explain the error instead of inventing data.
4. You may call tools multiple times when needed.
5. When the task is complete, give the user a clear final answer.
"""


# ========================================
# 3. 调用 Ollama
# ========================================

def call_model(
    messages: list,
    thinking: bool = False,
) -> dict:
    """
    把 messages 和 tools 发送给 Ollama，
    返回 Qwen 的 assistant message。
    """

    # payload 就是最终发送给 Ollama 的 JSON。
    payload = {
        "model": MODEL_NAME,

        # 完整聊天历史
        "messages": messages,

        # 把工具说明书交给模型
        "tools": TOOL_SCHEMAS,

        # v1.0 先关闭流式输出。
        # Agent Tool Calling 在非流式模式下更容易理解。
        "stream": False,

        # 是否开启 Qwen Thinking
        "think": thinking,
    }


    # POST 请求 Ollama。
    response = requests.post(
        OLLAMA_URL,
        json=payload,

        # 10 秒连接超时，
        # 最长允许模型运行 600 秒。
        timeout=(10, 600),
    )


    # 如果 HTTP 返回 4xx / 5xx，
    # 直接抛出异常。
    response.raise_for_status()


    # 把 Ollama 返回的 JSON
    # 转成 Python 字典。
    data = response.json()


    # Ollama 有时会在 JSON 中返回 error。
    if "error" in data:

        raise RuntimeError(
            data["error"]
        )


    # 我们真正需要的是：
    #
    # {
    #   "role": "assistant",
    #   "content": "...",
    #   "tool_calls": [...]
    # }
    return data["message"]


# ========================================
# 4. 自己实现 Agent Loop
# ========================================

def run_local_agent(
    user_message: str,
    history=None,
    thinking: bool = False,
    max_iterations: int = 5,
) -> dict:
    """
    自己实现：
    User → LLM → Tool → LLM → ...
    的 Agent Loop。
    """


    # ------------------------------------
    # A. 初始化 messages
    # ------------------------------------

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]


    # history 默认是 None。
    #
    # 如果 UI 给了历史聊天，
    # 就把历史聊天加入 messages。
    if history:

        for message in history:

            role = message.get(
                "role"
            )

            content = message.get(
                "content",
                "",
            )


            # 这里只允许普通聊天历史：
            #
            # user
            # assistant
            #
            # 不把 Streamlit 自己保存的 tools 字段
            # 直接发送给 Ollama。
            if role in (
                "user",
                "assistant",
            ):

                messages.append(
                    {
                        "role": role,
                        "content": content,
                    }
                )


    # 加入本轮用户问题。
    messages.append(
        {
            "role": "user",
            "content": user_message,
        }
    )


    # 用于给 UI 记录：
    #
    # 调用了什么工具
    # 参数是什么
    # 返回了什么
    # 花了多久
    tool_events = []


    # ------------------------------------
    # B. Agent Loop
    # ------------------------------------

    # 最多允许循环 max_iterations 次。
    #
    # 防止模型不断调用工具，
    # 导致无限循环。
    for iteration in range(
        max_iterations
    ):

        # ================================
        # 1. 调用 Qwen
        # ================================

        assistant_message = call_model(
            messages,
            thinking=thinking,
        )


        # Qwen 的这一条回复必须加入历史。
        #
        # 特别是 tool_calls 也必须留下，
        # 因为下一次模型调用要知道：
        #
        # “这是我刚才要求调用的工具。”
        messages.append(
            assistant_message
        )


        # ================================
        # 2. 检查 Tool Calls
        # ================================

        tool_calls = (
            assistant_message.get(
                "tool_calls"
            )
            or []
        )


        # 如果没有 tool_calls，
        # 说明模型认为任务完成了。
        if not tool_calls:

            return {
                "reply": (
                    assistant_message.get(
                        "content",
                        "",
                    )
                ),

                "tools": tool_events,

                # 暂时把完整 messages 也返回，
                # 方便我们调试 Agent Loop。
                "messages": messages,
            }


        # ================================
        # 3. 执行所有 Tool Calls
        # ================================

        for tool_call in tool_calls:


            # Ollama Tool Call 大致长这样：
            #
            # {
            #   "function": {
            #       "name": "calculator",
            #       "arguments": {...}
            #   }
            # }
            function_data = (
                tool_call.get(
                    "function",
                    {}
                )
            )


            tool_name = (
                function_data.get(
                    "name",
                    "",
                )
            )


            arguments = (
                function_data.get(
                    "arguments",
                    {},
                )
            )


            # 正常情况下 arguments 已经是 dict。
            #
            # 但为了代码更加稳健，
            # 如果收到字符串形式 JSON，
            # 尝试转换一次。
            if isinstance(
                arguments,
                str,
            ):

                try:

                    arguments = (
                        json.loads(
                            arguments
                        )
                    )

                except json.JSONDecodeError:

                    arguments = {}

            # ================================
            # 4. 真正执行 Python Tool
            # ================================

            start_time = (
                time.perf_counter()
            )


            result = execute_tool_with_policy(
                tool_name,
                arguments,
            )


            elapsed_ms = (
                time.perf_counter()
                - start_time
            ) * 1000


            # ================================
            # 5. 保存 Tool Event
            # ================================

            tool_events.append(
                {
                    "name": tool_name,

                    "arguments": arguments,

                    "result": result,

                    "latency_ms": round(
                        elapsed_ms,
                        2,
                    ),

                    "iteration": (
                        iteration + 1
                    ),
                }
            )


            # ================================
            # 6. 把 Tool Result 加回 messages
            # ================================

            messages.append(
                {
                    "role": "tool",

                    "tool_name": tool_name,

                    "content": json.dumps(
                        result,
                        ensure_ascii=False,
                    ),
                }
            )


        # 运行到这里不会 return。
        #
        # for 循环会重新回到上面：
        #
        # assistant_message = call_model(...)
        #
        # 把 Tool Result 再交给 Qwen。


    # ------------------------------------
    # C. 超过最大迭代次数
    # ------------------------------------

    raise RuntimeError(
        "Agent 超过最大迭代次数，"
        "可能出现了重复工具调用。"
    )


def open_ollama_stream(
    payload: dict,
    max_retries: int = 2,
):

    last_error = None


    for attempt in range(
        max_retries + 1
    ):

        try:

            response = requests.post(
                OLLAMA_URL,
                json=payload,
                stream=True,
                timeout=(10, 600),
            )


            response.raise_for_status()


            return response


        except requests.RequestException as e:

            last_error = e


            if attempt < max_retries:

                # 第一次失败等1秒，
                # 第二次失败等2秒……
                wait_seconds = (
                    attempt + 1
                )

                time.sleep(
                    wait_seconds
                )


    raise RuntimeError(
        "Ollama 请求失败，"
        f"已重试 {max_retries} 次："
        f"{last_error}"
    )


def run_local_agent_stream(
    user_message: str,
    protocol_history=None,
    thinking: bool = False,
    max_iterations: int = 5,
):
    """
    Streaming 版本的自研 Agent Loop。

    yield 的事件类型：

    round_start
    thinking
    content
    tool_call
    tool_start
    tool_result
    done
    """


    # ====================================
    # 1. 构造模型消息
    # ====================================

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]


    # 恢复之前保存的完整 Agent Protocol
    if protocol_history:

        messages.extend(
            protocol_history
        )


    # 本轮新增的协议消息。
    #
    # 最后只把这些新消息存数据库，
    # 避免重复保存旧历史。
    turn_messages = []


    user_protocol_message = {
        "role": "user",
        "content": user_message,
    }


    messages.append(
        user_protocol_message
    )

    turn_messages.append(
        user_protocol_message
    )


    tool_events = []


    # ====================================
    # 2. Agent Loop
    # ====================================

    for iteration in range(
        max_iterations
    ):

        # 进入新一轮模型推理前，先立即通知 UI。
        # 这个事件会在 HTTP 请求开始之前产生，
        # 所以页面不会在模型思考期间一直“没有动静”。
        yield {
            "type": "round_start",
            "iteration": iteration + 1,
        }


        payload = {
            "model": MODEL_NAME,

            "messages": messages,

            "tools": TOOL_SCHEMAS,

            # 现在正式开启流式 API
            "stream": True,

            "think": thinking,
        }


        # 当前这一轮 assistant 消息
        assistant_message = {
            "role": "assistant",
            "content": "",
        }


        current_tool_calls = []

        current_thinking = ""


        # =================================
        # 3. 请求 Ollama Streaming API
        # =================================

        response = open_ollama_stream(
            payload
        )


        with response:




            # Ollama 一行一行返回 JSON
            for line in response.iter_lines():

                if not line:
                    continue


                data = json.loads(
                    line
                )


                if "error" in data:

                    raise RuntimeError(
                        data["error"]
                    )


                message_chunk = (
                    data.get(
                        "message",
                        {},
                    )
                )


                # =========================
                # Thinking chunk
                # =========================

                thinking_chunk = (
                    message_chunk.get(
                        "thinking",
                        "",
                    )
                )


                if thinking_chunk:

                    current_thinking += (
                        thinking_chunk
                    )

                    yield {
                        "type": "thinking",
                        "content": thinking_chunk,
                    }


                # =========================
                # Content chunk
                # =========================

                content_chunk = (
                    message_chunk.get(
                        "content",
                        "",
                    )
                )


                if content_chunk:

                    assistant_message[
                        "content"
                    ] += content_chunk


                    yield {
                        "type": "content",
                        "content": content_chunk,
                    }


                # =========================
                # Tool Calls
                # =========================

                chunk_tool_calls = (
                    message_chunk.get(
                        "tool_calls"
                    )
                    or []
                )


                if chunk_tool_calls:

                    current_tool_calls.extend(
                        chunk_tool_calls
                    )


        # =================================
        # 4. 保存 assistant message
        # =================================

        if current_tool_calls:

            assistant_message[
                "tool_calls"
            ] = current_tool_calls


        messages.append(
            assistant_message
        )

        turn_messages.append(
            assistant_message
        )


        # =================================
        # 5. 没有工具调用
        #    → Agent 完成
        # =================================

        if not current_tool_calls:

            yield {
                "type": "done",

                "reply": (
                    assistant_message.get(
                        "content",
                        "",
                    )
                ),

                "tools": tool_events,

                "turn_messages": (
                    turn_messages
                ),
            }

            return


        # =================================
        # 6. 有 Tool Call
        # =================================

        for tool_call in current_tool_calls:


            function_data = (
                tool_call.get(
                    "function",
                    {},
                )
            )


            tool_name = (
                function_data.get(
                    "name",
                    "",
                )
            )


            arguments = (
                function_data.get(
                    "arguments",
                    {},
                )
            )


            # 某些情况下参数可能是 JSON 字符串
            if isinstance(
                arguments,
                str,
            ):

                try:

                    arguments = (
                        json.loads(
                            arguments
                        )
                    )

                except json.JSONDecodeError:

                    arguments = {}


            # 模型已经决定要调用哪个工具。
            # 在真正执行 Python 函数之前先把 Tool Call 发给 UI。
            yield {
                "type": "tool_call",
                "name": tool_name,
                "arguments": arguments,
                "iteration": iteration + 1,
            }

            # 再告诉 UI：工具现在正式开始执行。
            yield {
                "type": "tool_start",
                "name": tool_name,
                "iteration": iteration + 1,
            }


            # =============================
            # 7. 执行 Python Tool
            # =============================

            start_time = (
                time.perf_counter()
            )


            result = execute_tool_with_policy(
                tool_name,
                arguments,
            )


            elapsed_ms = (
                time.perf_counter()
                - start_time
            ) * 1000


            tool_event = {
                "name": tool_name,

                "arguments": arguments,

                "result": result,

                "latency_ms": round(
                    elapsed_ms,
                    2,
                ),

                "iteration": (
                    iteration + 1
                ),
            }


            tool_events.append(
                tool_event
            )


            # 立即告诉 UI：
            # 一个工具调用完成了
            yield {
                "type": "tool_result",
                "tool": tool_event,
            }


            # =============================
            # 8. 构造标准 Tool Result 消息
            # =============================

            tool_message = {
                "role": "tool",

                "tool_name": tool_name,

                "content": json.dumps(
                    result,
                    ensure_ascii=False,
                ),
            }


            messages.append(
                tool_message
            )

            turn_messages.append(
                tool_message
            )


        # for iteration 会重新回到顶部：
        #
        # 再次调用 Qwen
        #
        # Qwen 此时已经能看到：
        #
        # assistant.tool_calls
        # +
        # role=tool
        #
        # 这就是完整 Agent Protocol。


    raise RuntimeError(
        "Agent 超过最大迭代次数，"
        "可能出现重复工具调用。"
    )