# ========================================
# MyLocalAgent v1.0
# 自己实现 Agent Loop
# ========================================

# json：
# 用于 Python 字典和 JSON 字符串之间转换。
import json

from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)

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

from backend.mcp_bridge import (
    execute_mcp_tool,
    get_mcp_tool_schemas,
    get_tool_source,
    is_mcp_tool,
)


# ========================================
# 1. 模型配置
# ========================================

OLLAMA_URL = (
    "http://127.0.0.1:11434/api/chat"
)

MODEL_NAME = "qwen38-agent:latest"

# 同一轮最多并行执行多少个 Tool。
MAX_PARALLEL_TOOLS = 4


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
6. If several independent tools are needed, request them in the same response so they can run in parallel.
7. If a tool call fails, do not repeat the exact same call with the same arguments unless there is a clear reason.
8. Tools whose names start with mcp_ come from external MCP servers discovered through the Model Context Protocol.
9. Treat MCP tool results exactly like other tool results: never invent data that the MCP server did not return.
"""


# ========================================
# 3. 调用 Ollama
# ========================================

def call_model(
    messages: list,
    thinking: bool = False,
    tool_schemas=None,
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

        # 把本地 Tool + MCP Tool 的统一说明书交给模型。
        "tools": (
            tool_schemas
            if tool_schemas is not None
            else _get_model_tool_schemas()
        ),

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
# 3.4 Tool Catalog / Dispatch
# ========================================

def _get_model_tool_schemas() -> list:
    """
    把 MyLocalAgent 原生工具和 MCP 发现到的工具合并成一个目录。

    MCP discovery 失败时不会影响原生工具；
    mcp_bridge 会返回空列表并保存错误状态供 UI 查看。
    """

    mcp_schemas = get_mcp_tool_schemas()

    return [
        *TOOL_SCHEMAS,
        *mcp_schemas,
    ]


def _execute_tool_dispatch(
    tool_name: str,
    arguments: dict,
) -> dict:
    """根据 Tool 来源，把调用分发给原生 Runtime 或 MCP Bridge。"""

    if is_mcp_tool(tool_name):
        return execute_mcp_tool(
            tool_name,
            arguments,
        )

    return execute_tool_with_policy(
        tool_name,
        arguments,
    )


# ========================================
# 3.5 Tool Call 解析与执行辅助函数
# ========================================

def _normalize_tool_call(tool_call: dict) -> dict:
    """把 Ollama 返回的一条 tool_call 统一整理成 name + arguments。"""

    function_data = tool_call.get(
        "function",
        {},
    )

    tool_name = function_data.get(
        "name",
        "",
    )

    arguments = function_data.get(
        "arguments",
        {},
    )

    # 某些模型 / 兼容接口可能把 arguments 返回成 JSON 字符串。
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            arguments = {}

    # Tool Runtime 约定 arguments 必须是字典。
    if not isinstance(arguments, dict):
        arguments = {}

    return {
        "name": tool_name,
        "arguments": arguments,
    }


def _execute_prepared_tool(
    prepared_call: dict,
    iteration: int,
) -> tuple:
    """
    真正执行一条已经整理好的 Tool Call。

    返回：
        (index, tool_event, tool_message)

    index 用来保证：
    即使并行工具完成顺序不同，写回模型协议时仍保持模型原始调用顺序。
    """

    index = prepared_call["index"]
    tool_name = prepared_call["name"]
    arguments = prepared_call["arguments"]
    is_parallel = prepared_call.get(
        "parallel",
        False,
    )
    source = prepared_call.get(
        "source",
        get_tool_source(tool_name),
    )

    start_time = time.perf_counter()

    try:
        result = _execute_tool_dispatch(
            tool_name,
            arguments,
        )
    except Exception as e:
        # execute_tool_with_policy 本身通常会把错误转换成 dict；
        # 这里再做最后一道 Runtime 兜底。
        result = {
            "success": False,
            "error_type": "runtime_error",
            "error": str(e),
        }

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
        "iteration": iteration,
        "parallel": is_parallel,
        "batch_index": index + 1,
        "source": source,
    }

    tool_message = {
        "role": "tool",
        "tool_name": tool_name,
        "content": json.dumps(
            result,
            ensure_ascii=False,
        ),
    }

    return (
        index,
        tool_event,
        tool_message,
    )


def _prepare_tool_calls(tool_calls: list) -> list:
    """整理同一轮全部 Tool Calls，并标记是否属于并行批次。"""

    is_parallel = len(tool_calls) > 1
    prepared_calls = []

    for index, tool_call in enumerate(tool_calls):
        prepared = _normalize_tool_call(
            tool_call
        )
        prepared["index"] = index
        prepared["parallel"] = is_parallel
        prepared["source"] = get_tool_source(
            prepared["name"]
        )
        prepared_calls.append(
            prepared
        )

    return prepared_calls


# ========================================
# 4. 自己实现 Agent Loop
# ========================================

def run_local_agent(
    user_message: str,
    history=None,
    thinking: bool = False,
    max_iterations: int = 5,
) -> dict:
    """非流式 Agent Loop；同一轮多个独立 Tool Call 会并行执行。"""

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]

    if history:
        for message in history:
            role = message.get("role")
            content = message.get(
                "content",
                "",
            )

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

    messages.append(
        {
            "role": "user",
            "content": user_message,
        }
    )

    tool_events = []

    # 每轮 Agent 任务开始时只构建一次工具目录。
    # MCP schema 已在 bridge 中缓存，不会在每个模型 token 时重复 discovery。
    active_tool_schemas = _get_model_tool_schemas()

    for iteration_index in range(
        max_iterations
    ):
        iteration = iteration_index + 1

        assistant_message = call_model(
            messages,
            thinking=thinking,
            tool_schemas=active_tool_schemas,
        )

        messages.append(
            assistant_message
        )

        tool_calls = (
            assistant_message.get(
                "tool_calls"
            )
            or []
        )

        if not tool_calls:
            return {
                "reply": assistant_message.get(
                    "content",
                    "",
                ),
                "tools": tool_events,
                "messages": messages,
            }

        prepared_calls = _prepare_tool_calls(
            tool_calls
        )

        results_by_index = {}

        # 只有 1 个 Tool 时没必要创建额外的并行线程池。
        if len(prepared_calls) == 1:
            index, tool_event, tool_message = _execute_prepared_tool(
                prepared_calls[0],
                iteration,
            )
            results_by_index[index] = (
                tool_event,
                tool_message,
            )

        else:
            max_workers = min(
                MAX_PARALLEL_TOOLS,
                len(prepared_calls),
            )

            with ThreadPoolExecutor(
                max_workers=max_workers
            ) as executor:
                future_map = {
                    executor.submit(
                        _execute_prepared_tool,
                        prepared_call,
                        iteration,
                    ): prepared_call["index"]
                    for prepared_call in prepared_calls
                }

                for future in as_completed(
                    future_map
                ):
                    index, tool_event, tool_message = future.result()
                    results_by_index[index] = (
                        tool_event,
                        tool_message,
                    )

        # 无论工具完成顺序如何，协议写回保持模型原始 Tool Call 顺序。
        for index in range(
            len(prepared_calls)
        ):
            tool_event, tool_message = results_by_index[index]
            tool_events.append(
                tool_event
            )
            messages.append(
                tool_message
            )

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
    Streaming Agent Loop。

    v1.6 在 v1.5 基础上新增：
    - 动态发现 MCP Server Tool
    - 原生 Tool 与 MCP Tool 使用同一个模型工具目录
    - MCP Tool 通过标准 MCP tools/call 执行
    - 同一轮 Native + MCP Tool 仍可并行执行
    - tool_catalog 事件让 UI 显示工具来源数量
    """

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]

    if protocol_history:
        messages.extend(
            protocol_history
        )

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

    active_tool_schemas = _get_model_tool_schemas()
    native_tool_count = len(TOOL_SCHEMAS)
    mcp_tool_count = max(
        0,
        len(active_tool_schemas) - native_tool_count,
    )

    # 把“本轮模型到底拿到了多少工具”告诉 UI。
    yield {
        "type": "tool_catalog",
        "native_count": native_tool_count,
        "mcp_count": mcp_tool_count,
        "total_count": len(active_tool_schemas),
    }

    for iteration_index in range(
        max_iterations
    ):
        iteration = iteration_index + 1

        # 先告诉 UI：新一轮模型推理开始。
        yield {
            "type": "round_start",
            "iteration": iteration,
        }

        payload = {
            "model": MODEL_NAME,
            "messages": messages,
            "tools": active_tool_schemas,
            "stream": True,
            "think": thinking,
        }

        assistant_message = {
            "role": "assistant",
            "content": "",
        }

        current_tool_calls = []

        response = open_ollama_stream(
            payload
        )

        with response:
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

                message_chunk = data.get(
                    "message",
                    {},
                )

                thinking_chunk = message_chunk.get(
                    "thinking",
                    "",
                )

                if thinking_chunk:
                    yield {
                        "type": "thinking",
                        "content": thinking_chunk,
                    }

                content_chunk = message_chunk.get(
                    "content",
                    "",
                )

                if content_chunk:
                    assistant_message[
                        "content"
                    ] += content_chunk

                    yield {
                        "type": "content",
                        "content": content_chunk,
                    }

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

        # 没有 Tool Call，说明这一轮已经得到最终回答。
        if not current_tool_calls:
            yield {
                "type": "done",
                "reply": assistant_message.get(
                    "content",
                    "",
                ),
                "tools": tool_events,
                "turn_messages": turn_messages,
            }
            return

        prepared_calls = _prepare_tool_calls(
            current_tool_calls
        )

        is_parallel_batch = (
            len(prepared_calls) > 1
        )

        if is_parallel_batch:
            yield {
                "type": "tool_batch_start",
                "iteration": iteration,
                "count": len(prepared_calls),
                "tools": [
                    item["name"]
                    for item in prepared_calls
                ],
            }

        # 先一次性把本轮所有 Tool Call 告诉 UI，
        # 然后才开始真正执行。这样用户能看到“模型这轮想做什么”。
        for prepared_call in prepared_calls:
            yield {
                "type": "tool_call",
                "name": prepared_call["name"],
                "arguments": prepared_call["arguments"],
                "iteration": iteration,
                "parallel": is_parallel_batch,
                "batch_index": prepared_call["index"] + 1,
                "source": prepared_call["source"],
            }

            yield {
                "type": "tool_start",
                "name": prepared_call["name"],
                "iteration": iteration,
                "parallel": is_parallel_batch,
                "batch_index": prepared_call["index"] + 1,
                "source": prepared_call["source"],
            }

        results_by_index = {}

        if len(prepared_calls) == 1:
            index, tool_event, tool_message = _execute_prepared_tool(
                prepared_calls[0],
                iteration,
            )

            results_by_index[index] = (
                tool_event,
                tool_message,
            )

            # Tool 完成后立即发给 UI。
            yield {
                "type": "tool_result",
                "tool": tool_event,
            }

        else:
            max_workers = min(
                MAX_PARALLEL_TOOLS,
                len(prepared_calls),
            )

            with ThreadPoolExecutor(
                max_workers=max_workers
            ) as executor:
                future_map = {
                    executor.submit(
                        _execute_prepared_tool,
                        prepared_call,
                        iteration,
                    ): prepared_call["index"]
                    for prepared_call in prepared_calls
                }

                # 谁先完成，谁先把结果流式发给 UI。
                for future in as_completed(
                    future_map
                ):
                    index, tool_event, tool_message = future.result()
                    results_by_index[index] = (
                        tool_event,
                        tool_message,
                    )

                    yield {
                        "type": "tool_result",
                        "tool": tool_event,
                    }

            yield {
                "type": "tool_batch_done",
                "iteration": iteration,
                "count": len(prepared_calls),
            }

        # 关键：模型协议仍按“原始 Tool Call 顺序”写回，
        # 不受并行任务真实完成先后影响。
        for index in range(
            len(prepared_calls)
        ):
            tool_event, tool_message = results_by_index[index]

            tool_events.append(
                tool_event
            )
            messages.append(
                tool_message
            )
            turn_messages.append(
                tool_message
            )

    raise RuntimeError(
        "Agent 超过最大迭代次数，"
        "可能出现了重复工具调用。"
    )
