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
    execute_tool,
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


            result = execute_tool(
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