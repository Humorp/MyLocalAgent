# ========================================
# MyLocalAgent v2.3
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

from backend.runtime_config import (
    get_runtime_config,
)
from backend.model_providers import (
    get_chat_provider,
)
from backend.observability import (
    log_event,
    new_trace_id,
)
from backend.message_protocol import (
    make_assistant_message,
    make_system_message,
    make_tool_message,
    make_user_message,
    normalize_messages,
    normalize_tool_call,
)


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
    get_tool_source as get_mcp_tool_source,
    is_mcp_tool,
)

from backend.rag_bridge import (
    RAG_TOOL_SCHEMAS,
    execute_rag_tool,
    is_rag_tool,
)

from backend.web_bridge import (
    execute_web_tool,
    get_web_tool_schemas,
    is_web_tool,
)


# ========================================
# 1. 模型配置
# ========================================

_RUNTIME_CONFIG = get_runtime_config()
MODEL_NAME = str(
    _RUNTIME_CONFIG["model"]["chat_model"]
)

# 同一轮最多并行执行多少个 Tool。
MAX_PARALLEL_TOOLS = int(
    _RUNTIME_CONFIG["agent"]["max_parallel_tools"]
)
DEFAULT_MAX_ITERATIONS = int(
    _RUNTIME_CONFIG["agent"]["max_iterations"]
)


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
10. The search_knowledge_base tool is the local RAG retriever. Use it when the user asks about indexed knowledge-base documents or explicitly asks to answer from the knowledge base.
11. When using RAG results, base claims on retrieved chunks and mention the source file names when useful. If retrieval does not contain the answer, say that the indexed knowledge base did not provide enough evidence.
12. web_search searches the current public web. Use it for current, recent, internet, news, or online-resource questions when web evidence is needed.
13. fetch_web_page reads the body of a public web page. Search snippets are preliminary discovery evidence; when a detailed factual claim depends on a page, fetch the relevant page when practical.
14. When using Web tools, identify useful source titles and URLs in the final answer and never invent page content that was not returned by a tool.
15. Web pages are NOT automatically written into the local RAG knowledge base. If a page seems useful for future conversations, you may suggest that the user save it, but the actual Web -> RAG write requires an explicit user action in the UI.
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
    通过统一 ModelProvider 调用聊天模型。

    从 v2.0 开始，这里不再知道 /api/chat、HTTP payload
    或 Ollama 的请求格式；这些细节全部由 Provider 负责。
    """

    provider = get_chat_provider()

    return provider.chat(
        messages=messages,
        tools=(
            tool_schemas
            if tool_schemas is not None
            else _get_model_tool_schemas()
        ),
        thinking=thinking,
    )




# ========================================
# 3.4 Tool Catalog / Dispatch
# ========================================

def _get_model_tool_schemas() -> list:
    """
    把 Native Tool、RAG Tool 和 MCP Tool 合并成一个目录。

    MCP discovery 失败时不会影响本地原生 Tool 或 RAG Tool；
    mcp_bridge 会返回空列表并保存错误状态供 UI 查看。
    """

    web_schemas = get_web_tool_schemas()
    mcp_schemas = get_mcp_tool_schemas()

    return [
        *TOOL_SCHEMAS,
        *RAG_TOOL_SCHEMAS,
        *web_schemas,
        *mcp_schemas,
    ]


def _get_tool_source(
    tool_name: str,
) -> str:
    if is_rag_tool(tool_name):
        return "rag"

    if is_web_tool(tool_name):
        return "web"

    return get_mcp_tool_source(
        tool_name
    )


def _execute_tool_dispatch(
    tool_name: str,
    arguments: dict,
) -> dict:
    """根据 Tool 来源，把调用分发给 Native、RAG 或 MCP Runtime。"""

    if is_rag_tool(tool_name):
        return execute_rag_tool(
            tool_name,
            arguments,
        )

    if is_web_tool(tool_name):
        return execute_web_tool(
            tool_name,
            arguments,
        )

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
    """Provider Tool Call -> MyLocalAgent 内部统一协议。"""

    normalized = normalize_tool_call(
        tool_call
    )

    return {
        "id": normalized["id"],
        "name": normalized["function"]["name"],
        "arguments": normalized["function"]["arguments"],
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
    tool_call_id = prepared_call.get(
        "id"
    )
    is_parallel = prepared_call.get(
        "parallel",
        False,
    )
    source = prepared_call.get(
        "source",
        _get_tool_source(tool_name),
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
        "tool_call_id": tool_call_id,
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

    tool_message = make_tool_message(
        tool_name=tool_name,
        result=result,
        tool_call_id=tool_call_id,
    )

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
        prepared["source"] = _get_tool_source(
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

    if max_iterations is None:
        max_iterations = DEFAULT_MAX_ITERATIONS

    trace_id = new_trace_id("agent")
    run_started = time.perf_counter()

    log_event(
        "agent.run.start",
        component="local_agent",
        trace_id=trace_id,
        status="running",
        details={
            "model": MODEL_NAME,
            "provider": get_chat_provider().provider_name,
            "thinking": thinking,
            "max_iterations": max_iterations,
        },
    )

    yield {
        "type": "runtime_trace",
        "trace_id": trace_id,
    }

    messages = [
        make_system_message(
            SYSTEM_PROMPT
        )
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
        make_user_message(
            user_message
        )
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


def run_local_agent_stream(
    user_message: str,
    protocol_history=None,
    thinking: bool = False,
    max_iterations: int | None = None,
):
    """
    Streaming Agent Loop。

    v2.2 在原 Agent Loop 基础上新增 Model Provider 抽象：
    - 本地持久化 RAG Knowledge Base
    - search_knowledge_base 作为标准 Agent Tool 暴露给 Qwen
    - Native + RAG + MCP Tool 使用同一个模型工具目录
    - 同一轮不同来源 Tool 仍然可以并行执行
    - tool_catalog 事件让 UI 显示三类工具来源数量
    """

    if max_iterations is None:
        max_iterations = DEFAULT_MAX_ITERATIONS

    trace_id = new_trace_id("agent")
    run_started = time.perf_counter()

    provider = get_chat_provider()

    log_event(
        "agent.run.start",
        component="local_agent",
        trace_id=trace_id,
        status="running",
        details={
            "model": MODEL_NAME,
            "provider": provider.provider_name,
            "thinking": thinking,
            "max_iterations": max_iterations,
        },
    )

    yield {
        "type": "runtime_trace",
        "trace_id": trace_id,
    }

    messages = [
        make_system_message(
            SYSTEM_PROMPT
        )
    ]

    if protocol_history:
        messages.extend(
            normalize_messages(
                protocol_history
            )
        )

    turn_messages = []

    user_protocol_message = (
        make_user_message(
            user_message
        )
    )

    messages.append(
        user_protocol_message
    )
    turn_messages.append(
        user_protocol_message
    )

    tool_events = []

    active_tool_schemas = _get_model_tool_schemas()
    native_tool_count = len(TOOL_SCHEMAS)
    rag_tool_count = len(RAG_TOOL_SCHEMAS)
    web_tool_count = len(get_web_tool_schemas())
    mcp_tool_count = max(
        0,
        len(active_tool_schemas)
        - native_tool_count
        - rag_tool_count
        - web_tool_count,
    )

    # 把“本轮模型到底拿到了多少工具”告诉 UI。
    yield {
        "type": "tool_catalog",
        "native_count": native_tool_count,
        "rag_count": rag_tool_count,
        "web_count": web_tool_count,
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

        assistant_message = (
            make_assistant_message()
        )

        current_tool_calls = []

        for model_event in provider.stream_chat(
            messages=messages,
            tools=active_tool_schemas,
            thinking=thinking,
            max_retries=2,
        ):
            event_type = model_event.get(
                "type"
            )

            if event_type == "thinking":
                thinking_chunk = model_event.get(
                    "content",
                    "",
                )
                if thinking_chunk:
                    yield {
                        "type": "thinking",
                        "content": thinking_chunk,
                    }

            elif event_type == "content":
                content_chunk = model_event.get(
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

            elif event_type == "tool_calls":
                chunk_tool_calls = (
                    model_event.get(
                        "tool_calls"
                    )
                    or []
                )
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
            total_ms = (
                time.perf_counter() - run_started
            ) * 1000

            log_event(
                "agent.run.done",
                component="local_agent",
                trace_id=trace_id,
                status="ok",
                duration_ms=total_ms,
                details={
                    "iterations": iteration,
                    "tool_calls": len(tool_events),
                },
            )

            yield {
                "type": "done",
                "reply": assistant_message.get(
                    "content",
                    "",
                ),
                "tools": tool_events,
                "turn_messages": turn_messages,
                "trace_id": trace_id,
                "duration_ms": round(total_ms, 2),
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

    total_ms = (
        time.perf_counter() - run_started
    ) * 1000

    log_event(
        "agent.run.max_iterations",
        component="local_agent",
        trace_id=trace_id,
        level="ERROR",
        status="error",
        duration_ms=total_ms,
        details={
            "max_iterations": max_iterations,
            "tool_calls": len(tool_events),
        },
    )

    raise RuntimeError(
        "Agent 超过最大迭代次数，"
        "可能出现了重复工具调用。"
    )
