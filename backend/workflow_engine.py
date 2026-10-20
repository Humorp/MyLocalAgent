# ========================================
# MyLocalAgent v2.0
# Workflow / State Machine Runtime
# ========================================

import json
import time
import uuid
from pathlib import Path

from backend.runtime_config import get_runtime_config
from backend.model_providers import get_chat_provider
from backend.observability import log_event

_RUNTIME_CONFIG = get_runtime_config()
MODEL_NAME = str(
    _RUNTIME_CONFIG["model"]["chat_model"]
)


# ========================================
# 1. Workflow Graph
# ========================================
#
# START
#   ↓
# route_task
#   ├── rag     → rag_retrieve ─┐
#   ├── csv     → csv_analyze ──┼→ compose_answer → validate_output → END
#   └── general → general_answer ┘
#
# 任意关键节点失败：
#   ↓
# error_answer → END
#
# 和 Agent Loop 最大区别：
# - Agent：LLM 每一轮自己决定下一步做什么。
# - Workflow：代码提前规定允许经过哪些 Node / Edge。

WORKFLOW_NODES = {
    "route_task": "任务路由",
    "rag_retrieve": "RAG 检索",
    "csv_analyze": "CSV 分析",
    "general_answer": "普通回答",
    "compose_answer": "基于证据生成回答",
    "validate_output": "输出校验",
    "error_answer": "错误收束",
}

WORKFLOW_GRAPH = {
    "START": ["route_task"],
    "route_task": [
        "rag_retrieve",
        "csv_analyze",
        "general_answer",
    ],
    "rag_retrieve": [
        "compose_answer",
        "error_answer",
    ],
    "csv_analyze": [
        "compose_answer",
        "error_answer",
    ],
    "general_answer": [
        "validate_output",
    ],
    "compose_answer": [
        "validate_output",
    ],
    "validate_output": [
        "END",
        "error_answer",
    ],
    "error_answer": ["END"],
}


# ========================================
# 2. Workflow State
# ========================================

def create_workflow_state(
    user_message: str,
    conversation_files=None,
    history=None,
    thinking: bool = False,
) -> dict:
    """创建一份贯穿整个 Workflow 的共享 State。"""

    return {
        "workflow_id": uuid.uuid4().hex[:10],
        "user_message": str(user_message or "").strip(),
        "conversation_files": list(conversation_files or []),
        "history": list(history or []),
        "thinking": bool(thinking),
        "route": None,
        "route_reason": "",
        "selected_file": None,
        "evidence": None,
        "tool_events": [],
        "final_answer": "",
        "validation_passed": False,
        "validation_note": "",
        "error": None,
        "node_history": [],
    }


# ========================================
# 3. Conditional Router
# ========================================

def classify_route(
    user_message: str,
    conversation_files=None,
) -> tuple[str, str]:
    """
    用确定性规则做第一次路由。

    v1.10 故意不用 LLM Router，目的是让你清楚看到：
    Workflow 的 Edge 可以由代码控制，而不是每一步都交给模型自由决定。
    """

    message = str(user_message or "").lower()
    files = [
        str(item)
        for item in (conversation_files or [])
    ]

    rag_keywords = (
        "rag",
        "知识库",
        "知识库里",
        "索引文档",
        "根据我的知识库",
        "从知识库",
        "检索资料",
    )

    csv_keywords = (
        "csv",
        "表格",
        "数据集",
        "缺失值",
        "行数",
        "列数",
        "数据分析",
        "统计",
    )

    if any(
        keyword in message
        for keyword in rag_keywords
    ):
        return (
            "rag",
            "用户明确要求从 RAG / 知识库获取信息",
        )

    csv_files = [
        item
        for item in files
        if item.lower().endswith(".csv")
    ]

    if csv_files and any(
        keyword in message
        for keyword in csv_keywords
    ):
        return (
            "csv",
            "当前对话存在 CSV 文件，且问题要求数据 / CSV 分析",
        )

    return (
        "general",
        "未命中 RAG 或 CSV 固定流程，进入普通生成节点",
    )


def _select_csv_file(
    user_message: str,
    conversation_files: list,
):
    csv_files = [
        str(item)
        for item in conversation_files
        if str(item).lower().endswith(".csv")
    ]

    if not csv_files:
        return None

    message = str(user_message or "").lower()

    # 如果用户明确提到了某个文件名，优先选它。
    for item in csv_files:
        name = Path(item).name.lower()
        if name in message:
            return item

    # 否则使用当前对话里的第一个 CSV。
    return csv_files[0]


# ========================================
# 4. Node Functions
# ========================================

def route_task_node(state: dict) -> None:
    route, reason = classify_route(
        state["user_message"],
        state["conversation_files"],
    )

    state["route"] = route
    state["route_reason"] = reason


def rag_retrieve_node(state: dict) -> dict:
    # Lazy import：只有真的进入 RAG Node 时才加载 RAG Runtime。
    from backend.rag_bridge import execute_rag_tool

    arguments = {
        "query": state["user_message"],
        "top_k": 4,
    }

    start_time = time.perf_counter()
    result = execute_rag_tool(
        "search_knowledge_base",
        arguments,
    )
    elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    tool_event = {
        "name": "search_knowledge_base",
        "arguments": arguments,
        "result": result,
        "latency_ms": round(elapsed_ms, 2),
        "iteration": None,
        "parallel": False,
        "source": "rag",
        "workflow_node": "rag_retrieve",
    }

    state["tool_events"].append(
        tool_event
    )
    state["evidence"] = result

    if not (
        isinstance(result, dict)
        and result.get("success")
        and result.get("matches")
    ):
        state["error"] = (
            result.get("error", "RAG 没有返回可用证据")
            if isinstance(result, dict)
            else "RAG 没有返回可用证据"
        )

    return tool_event


def csv_analyze_node(state: dict) -> dict:
    # Lazy import：只有真的进入 CSV Node 时才加载 Native Tool Runtime。
    from backend.tool_runtime import execute_tool_with_policy

    selected_file = _select_csv_file(
        state["user_message"],
        state["conversation_files"],
    )

    state["selected_file"] = selected_file

    if not selected_file:
        result = {
            "success": False,
            "error_type": "missing_csv",
            "error": "Workflow CSV 分支没有找到当前对话中的 CSV 文件。",
        }
        tool_event = {
            "name": "analyze_csv",
            "arguments": {},
            "result": result,
            "latency_ms": 0.0,
            "iteration": None,
            "parallel": False,
            "source": "native",
            "workflow_node": "csv_analyze",
        }
        state["tool_events"].append(
            tool_event
        )
        state["evidence"] = result
        state["error"] = result["error"]
        return tool_event

    arguments = {
        "relative_path": selected_file,
    }

    start_time = time.perf_counter()
    result = execute_tool_with_policy(
        "analyze_csv",
        arguments,
    )
    elapsed_ms = (
        time.perf_counter() - start_time
    ) * 1000

    tool_event = {
        "name": "analyze_csv",
        "arguments": arguments,
        "result": result,
        "latency_ms": round(elapsed_ms, 2),
        "iteration": None,
        "parallel": False,
        "source": "native",
        "workflow_node": "csv_analyze",
    }

    state["tool_events"].append(
        tool_event
    )
    state["evidence"] = result

    if not (
        isinstance(result, dict)
        and result.get("success", True)
    ):
        state["error"] = (
            result.get("error", "CSV 分析失败")
            if isinstance(result, dict)
            else "CSV 分析失败"
        )

    return tool_event


def validate_output_node(state: dict) -> None:
    answer = str(
        state.get("final_answer")
        or ""
    ).strip()

    if state.get("error"):
        state["validation_passed"] = False
        state["validation_note"] = (
            "上游节点存在错误，不能通过输出校验"
        )
        return

    if not answer:
        state["validation_passed"] = False
        state["validation_note"] = (
            "最终回答为空"
        )
        return

    # RAG 分支必须真的有检索证据。
    if state.get("route") == "rag":
        evidence = state.get("evidence") or {}
        if not evidence.get("matches"):
            state["validation_passed"] = False
            state["validation_note"] = (
                "RAG 分支没有检索到任何 Chunk"
            )
            return

    state["validation_passed"] = True
    state["validation_note"] = (
        "回答非空，且所需上游证据已成功产生"
    )


def error_answer_node(state: dict) -> None:
    error = state.get("error") or (
        state.get("validation_note")
        or "Workflow 未能完成任务"
    )

    state["final_answer"] = (
        "Workflow 没有完成预定流程。\n\n"
        f"原因：{error}"
    )


# ========================================
# 5. Model Generation Nodes
# ========================================

def _normalise_history(history: list) -> list:
    result = []

    for message in history[-12:]:
        role = message.get("role")
        content = message.get(
            "content",
            "",
        )

        if role in (
            "user",
            "assistant",
        ):
            result.append(
                {
                    "role": role,
                    "content": content,
                }
            )

    return result


def _stream_model(
    messages: list,
    thinking: bool = False,
):
    provider = get_chat_provider()

    for event in provider.stream_chat(
        messages=messages,
        tools=None,
        thinking=thinking,
    ):
        event_type = event.get("type")

        if event_type in (
            "thinking",
            "content",
        ):
            yield event


def _evidence_for_prompt(state: dict) -> str:
    evidence = state.get("evidence")

    if evidence is None:
        return "没有外部证据。"

    text = json.dumps(
        evidence,
        ensure_ascii=False,
        indent=2,
        default=str,
    )

    # 避免把超大的 CSV preview 全塞入上下文。
    return text[:18000]


def _general_messages(state: dict) -> list:
    return [
        {
            "role": "system",
            "content": (
                "You are the generation node inside MyLocalAgent Workflow. "
                "Answer the user's request clearly. You are not deciding the workflow route; "
                "the workflow engine already made that decision."
            ),
        },
        *_normalise_history(
            state.get("history") or []
        ),
        {
            "role": "user",
            "content": state["user_message"],
        },
    ]


def _compose_messages(state: dict) -> list:
    route = state.get("route")

    if route == "rag":
        instruction = (
            "The workflow has already retrieved evidence from the local RAG knowledge base. "
            "Answer only from the supplied retrieval evidence. Mention source file names and "
            "do not invent claims that are absent from the chunks."
        )
    elif route == "csv":
        instruction = (
            "The workflow has already executed the CSV analysis tool. "
            "Answer using the supplied tool result. Explain the important statistics clearly "
            "and do not invent values that the tool did not return."
        )
    else:
        instruction = (
            "Use the supplied workflow evidence to answer clearly."
        )

    return [
        {
            "role": "system",
            "content": instruction,
        },
        {
            "role": "user",
            "content": (
                f"用户问题：\n{state['user_message']}\n\n"
                "Workflow 已获得的证据：\n"
                f"{_evidence_for_prompt(state)}"
            ),
        },
    ]


# ========================================
# 6. Edge Resolver
# ========================================

def resolve_next_node(
    current_node: str,
    state: dict,
) -> str:
    if current_node == "START":
        return "route_task"

    if current_node == "route_task":
        route = state.get("route")
        return {
            "rag": "rag_retrieve",
            "csv": "csv_analyze",
            "general": "general_answer",
        }.get(
            route,
            "error_answer",
        )

    if current_node in (
        "rag_retrieve",
        "csv_analyze",
    ):
        if state.get("error"):
            return "error_answer"
        return "compose_answer"

    if current_node in (
        "general_answer",
        "compose_answer",
    ):
        return "validate_output"

    if current_node == "validate_output":
        if state.get(
            "validation_passed"
        ):
            return "END"
        return "error_answer"

    if current_node == "error_answer":
        return "END"

    return "error_answer"


# ========================================
# 7. Streaming Workflow Runner
# ========================================

def run_workflow_stream(
    user_message: str,
    conversation_files=None,
    history=None,
    thinking: bool = False,
):
    """
    运行一张显式 State Machine。

    这里没有让 LLM 自由选择 Tool / 下一步节点。
    Node 和 Edge 都由代码固定，模型只在生成节点里负责语言生成。
    """

    state = create_workflow_state(
        user_message=user_message,
        conversation_files=conversation_files,
        history=history,
        thinking=thinking,
    )

    run_started = time.perf_counter()

    log_event(
        "workflow.run.start",
        component="workflow",
        trace_id=state["workflow_id"],
        status="running",
        details={
            "model": MODEL_NAME,
            "provider": get_chat_provider().provider_name,
            "thinking": thinking,
        },
    )

    yield {
        "type": "workflow_start",
        "workflow_id": state["workflow_id"],
    }

    current_node = "START"
    next_node = resolve_next_node(
        current_node,
        state,
    )

    yield {
        "type": "workflow_transition",
        "from": "START",
        "to": next_node,
    }

    current_node = next_node

    # 防止 State Machine 因代码错误出现无限环。
    for step_index in range(12):
        if current_node == "END":
            total_ms = (
                time.perf_counter() - run_started
            ) * 1000

            log_event(
                "workflow.run.done",
                component="workflow",
                trace_id=state["workflow_id"],
                status=(
                    "ok"
                    if state.get("validation_passed")
                    else "error"
                ),
                duration_ms=total_ms,
                details={
                    "route": state.get("route"),
                    "tool_calls": len(
                        state.get("tool_events", [])
                    ),
                    "node_count": len(
                        state.get("node_history", [])
                    ),
                },
            )

            yield {
                "type": "workflow_done",
                "reply": state["final_answer"],
                "tools": state["tool_events"],
                "duration_ms": round(total_ms, 2),
                "state": {
                    "workflow_id": state["workflow_id"],
                    "route": state["route"],
                    "validation_passed": state["validation_passed"],
                    "validation_note": state["validation_note"],
                    "node_history": state["node_history"],
                },
            }
            return

        state["node_history"].append(
            current_node
        )

        yield {
            "type": "workflow_node_start",
            "node": current_node,
            "label": WORKFLOW_NODES.get(
                current_node,
                current_node,
            ),
            "step": step_index + 1,
        }

        # --------------------------------
        # route_task
        # --------------------------------
        if current_node == "route_task":
            route_task_node(state)

            yield {
                "type": "workflow_route",
                "route": state["route"],
                "reason": state["route_reason"],
            }

        # --------------------------------
        # rag_retrieve
        # --------------------------------
        elif current_node == "rag_retrieve":
            yield {
                "type": "workflow_tool_start",
                "node": current_node,
                "name": "search_knowledge_base",
                "source": "rag",
            }

            tool_event = rag_retrieve_node(
                state
            )

            yield {
                "type": "workflow_tool_result",
                "tool": tool_event,
            }

        # --------------------------------
        # csv_analyze
        # --------------------------------
        elif current_node == "csv_analyze":
            selected = _select_csv_file(
                state["user_message"],
                state["conversation_files"],
            )

            yield {
                "type": "workflow_tool_start",
                "node": current_node,
                "name": "analyze_csv",
                "source": "native",
                "file": selected,
            }

            tool_event = csv_analyze_node(
                state
            )

            yield {
                "type": "workflow_tool_result",
                "tool": tool_event,
            }

        # --------------------------------
        # model generation nodes
        # --------------------------------
        elif current_node in (
            "general_answer",
            "compose_answer",
        ):
            if current_node == "general_answer":
                messages = _general_messages(
                    state
                )
            else:
                messages = _compose_messages(
                    state
                )

            answer_parts = []

            for chunk in _stream_model(
                messages,
                thinking=state["thinking"],
            ):
                if chunk["type"] == "thinking":
                    yield {
                        "type": "workflow_thinking",
                        "content": chunk["content"],
                        "node": current_node,
                    }
                else:
                    answer_parts.append(
                        chunk["content"]
                    )
                    yield {
                        "type": "workflow_content",
                        "content": chunk["content"],
                        "node": current_node,
                    }

            state["final_answer"] = "".join(
                answer_parts
            )

        # --------------------------------
        # validate_output
        # --------------------------------
        elif current_node == "validate_output":
            validate_output_node(
                state
            )

            yield {
                "type": "workflow_validation",
                "passed": state[
                    "validation_passed"
                ],
                "note": state[
                    "validation_note"
                ],
            }

        # --------------------------------
        # error_answer
        # --------------------------------
        elif current_node == "error_answer":
            error_answer_node(state)

            yield {
                "type": "workflow_content",
                "content": state[
                    "final_answer"
                ],
                "node": current_node,
                "replace": True,
            }

        yield {
            "type": "workflow_node_done",
            "node": current_node,
        }

        next_node = resolve_next_node(
            current_node,
            state,
        )

        yield {
            "type": "workflow_transition",
            "from": current_node,
            "to": next_node,
        }

        current_node = next_node

    total_ms = (
        time.perf_counter() - run_started
    ) * 1000

    log_event(
        "workflow.run.loop_guard",
        component="workflow",
        trace_id=state["workflow_id"],
        level="ERROR",
        status="error",
        duration_ms=total_ms,
        details={
            "node_history": state.get("node_history", []),
        },
    )

    raise RuntimeError(
        "Workflow 超过最大节点步数，"
        "状态机可能出现了意外循环。"
    )


def get_workflow_graph_text() -> str:
    return (
        "START\n"
        "  ↓\n"
        "route_task\n"
        "  ├─ RAG → rag_retrieve ─┐\n"
        "  ├─ CSV → csv_analyze ──┼→ compose_answer → validate_output → END\n"
        "  └─ General → general_answer ───────────────→ validate_output → END\n"
        "\n"
        "任意关键节点失败 → error_answer → END"
    )
