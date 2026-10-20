# ========================================
# MyLocalAgent v2.0
# Multi-Agent Orchestrator
# ========================================
#
# 这一版不是“启动多个不同的大模型”。
# 当前仍然可以只使用同一个本地 Qwen 模型，
# 但让它在不同、隔离的角色上下文中分别扮演：
#
# Planner      → 拆解任务
# Researcher   → 检索本地 RAG
# Data Analyst → 分析 CSV
# Generalist   → 处理普通子任务
# Reviewer     → 汇总、校验并生成最终答案
#
# 真正的 Multi-Agent 核心在于：
# 1. 每个 Agent 有独立角色 / Prompt / 输入上下文
# 2. Orchestrator 明确管理 Agent 之间的数据流
# 3. 多个 Worker 可以并行执行互不依赖的子任务
# 4. Reviewer 不直接重复做任务，而是审查 Worker 产物

import json
import re
import time
import uuid
from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)
from pathlib import Path

from backend.runtime_config import (
    get_runtime_config,
)
from backend.model_providers import (
    get_chat_provider,
)
from backend.observability import log_event


_RUNTIME_CONFIG = get_runtime_config()
MODEL_NAME = str(
    _RUNTIME_CONFIG["model"]["chat_model"]
)
MAX_WORKERS = int(
    _RUNTIME_CONFIG["multi_agent"]["max_workers"]
)
MAX_PLAN_TASKS = int(
    _RUNTIME_CONFIG["multi_agent"]["max_plan_tasks"]
)


AGENT_LABELS = {
    "planner": "Planner / 规划者",
    "researcher": "Researcher / 知识库研究员",
    "data_analyst": "Data Analyst / 数据分析员",
    "generalist": "Generalist / 通用执行员",
    "reviewer": "Reviewer / 审核整合者",
}

ALLOWED_WORKERS = {
    "researcher",
    "data_analyst",
    "generalist",
}


# ========================================
# 1. Multi-Agent State
# ========================================

def create_multi_agent_state(
    user_message: str,
    conversation_files=None,
    history=None,
    thinking: bool = False,
) -> dict:
    return {
        "run_id": uuid.uuid4().hex[:10],
        "user_message": str(user_message or "").strip(),
        "conversation_files": list(conversation_files or []),
        "history": list(history or []),
        "thinking": bool(thinking),
        "plan": None,
        "plan_source": None,
        "worker_results": [],
        "tool_events": [],
        "final_answer": "",
        "errors": [],
    }


# ========================================
# 2. Common Model Helpers
# ========================================

def _normalise_history(history: list) -> list:
    result = []

    for message in (history or [])[-10:]:
        role = message.get("role")
        content = message.get("content", "")

        if role in ("user", "assistant"):
            result.append(
                {
                    "role": role,
                    "content": content,
                }
            )

    return result


def _call_model_once(
    messages: list,
    thinking: bool = False,
) -> str:
    provider = get_chat_provider()
    message = provider.chat(
        messages=messages,
        tools=None,
        thinking=thinking,
    )

    return str(
        message.get(
            "content",
            "",
        )
    ).strip()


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
        if event.get("type") in (
            "thinking",
            "content",
        ):
            yield event


# ========================================
# 3. Planner
# ========================================

def select_csv_file(
    user_message: str,
    conversation_files=None,
):
    csv_files = [
        str(item)
        for item in (conversation_files or [])
        if str(item).lower().endswith(".csv")
    ]

    if not csv_files:
        return None

    message = str(user_message or "").lower()

    for item in csv_files:
        if Path(item).name.lower() in message:
            return item

    return csv_files[0]


def build_fallback_plan(
    user_message: str,
    conversation_files=None,
    rag_available: bool = False,
) -> dict:
    """
    Planner 模型失效 / JSON 解析失败时的确定性后备规划器。

    这不是主要 Planner，目的是保证 Multi-Agent Runtime
    不会因为一次 Planner 输出格式不规范就完全不可用。
    """

    message = str(user_message or "").lower()
    files = list(conversation_files or [])

    rag_keywords = (
        "rag",
        "知识库",
        "索引",
        "资料库",
        "根据文档",
        "根据我的资料",
    )

    csv_keywords = (
        "csv",
        "数据",
        "数据集",
        "表格",
        "缺失值",
        "均值",
        "统计",
        "行数",
        "列数",
        "分析",
    )

    tasks = []

    if rag_available and any(
        keyword in message
        for keyword in rag_keywords
    ):
        tasks.append(
            {
                "id": "task_1",
                "agent": "researcher",
                "instruction": (
                    "从本地 RAG 知识库检索与用户问题最相关的证据，"
                    "基于检索结果形成研究结论，并明确来源文件。"
                ),
            }
        )

    has_csv = any(
        str(item).lower().endswith(".csv")
        for item in files
    )

    if has_csv and any(
        keyword in message
        for keyword in csv_keywords
    ):
        tasks.append(
            {
                "id": f"task_{len(tasks) + 1}",
                "agent": "data_analyst",
                "instruction": (
                    "分析当前对话中的 CSV 数据，提取与用户问题相关的"
                    "行列、缺失值和数值统计，并给出数据层面的结论。"
                ),
            }
        )

    if not tasks:
        tasks.append(
            {
                "id": "task_1",
                "agent": "generalist",
                "instruction": (
                    "直接分析并回答用户问题；不虚构不存在的外部证据。"
                ),
            }
        )

    return {
        "reason": "Planner 后备规则根据问题和当前资源生成计划。",
        "tasks": tasks[:MAX_PLAN_TASKS],
    }


def _extract_json_object(text: str):
    text = str(text or "").strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 兼容模型偶尔输出 ```json ... ``` 或解释文字。
    fenced = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if fenced:
        try:
            return json.loads(
                fenced.group(1)
            )
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")

    if start >= 0 and end > start:
        try:
            return json.loads(
                text[start : end + 1]
            )
        except json.JSONDecodeError:
            return None

    return None


def normalize_plan(
    plan,
    user_message: str,
    conversation_files=None,
    rag_available: bool = False,
) -> dict:
    """校验 Planner 输出，防止模型发明 Agent 类型或生成失控任务数。"""

    if not isinstance(plan, dict):
        return build_fallback_plan(
            user_message,
            conversation_files,
            rag_available,
        )

    raw_tasks = plan.get("tasks")

    if not isinstance(raw_tasks, list):
        return build_fallback_plan(
            user_message,
            conversation_files,
            rag_available,
        )

    tasks = []
    used_agents = set()

    for raw_task in raw_tasks:
        if not isinstance(raw_task, dict):
            continue

        agent = str(
            raw_task.get("agent", "")
        ).strip()

        instruction = str(
            raw_task.get("instruction", "")
        ).strip()

        if agent not in ALLOWED_WORKERS:
            continue

        if not instruction:
            continue

        # v1.11 为了教学清楚，同一角色每轮只启动一个实例。
        if agent in used_agents:
            continue

        used_agents.add(agent)

        tasks.append(
            {
                "id": f"task_{len(tasks) + 1}",
                "agent": agent,
                "instruction": instruction,
            }
        )

        if len(tasks) >= MAX_PLAN_TASKS:
            break

    if not tasks:
        return build_fallback_plan(
            user_message,
            conversation_files,
            rag_available,
        )

    return {
        "reason": str(
            plan.get("reason")
            or "Planner 将任务拆给专门 Worker。"
        ).strip(),
        "tasks": tasks,
    }


def _planner_messages(
    state: dict,
    rag_available: bool,
) -> list:
    files = state.get(
        "conversation_files",
        [],
    )

    resource_text = (
        "当前可用资源：\n"
        f"- RAG 知识库：{'可用' if rag_available else '当前没有已索引文档'}\n"
        f"- 当前对话文件：{json.dumps(files, ensure_ascii=False)}\n"
    )

    return [
        {
            "role": "system",
            "content": (
                "You are the Planner agent inside MyLocalAgent. "
                "Decompose the user's request into the smallest useful set of independent tasks. "
                "Available worker agents are only: researcher, data_analyst, generalist. "
                "researcher uses the local indexed RAG knowledge base. "
                "data_analyst analyzes CSV files from the current conversation. "
                "generalist handles ordinary reasoning/writing that does not need those resources. "
                "Use multiple workers only when the user genuinely asks for multiple independent capabilities. "
                "Do not invent files or resources. Return JSON only with this exact structure: "
                '{"reason":"...","tasks":[{"agent":"researcher|data_analyst|generalist","instruction":"..."}]}. '
                "Maximum 3 tasks."
            ),
        },
        {
            "role": "user",
            "content": (
                f"{resource_text}\n"
                f"用户请求：\n{state['user_message']}"
            ),
        },
    ]


def build_plan(state: dict) -> tuple[dict, str, str]:
    from backend.rag_manager import get_rag_status

    rag_status = get_rag_status()
    rag_available = (
        int(rag_status.get("source_count", 0)) > 0
    )

    raw_text = ""

    try:
        raw_text = _call_model_once(
            _planner_messages(
                state,
                rag_available,
            ),
            # Planner 主要输出结构，不需要长思考。
            thinking=False,
        )
        parsed = _extract_json_object(
            raw_text
        )
        plan = normalize_plan(
            parsed,
            state["user_message"],
            state["conversation_files"],
            rag_available,
        )

        # 能解析成合法 JSON 时标记为 llm；否则 normalize_plan 会回退。
        source = (
            "llm"
            if isinstance(parsed, dict)
            and isinstance(parsed.get("tasks"), list)
            else "fallback"
        )

        return plan, source, raw_text

    except Exception as exc:
        plan = build_fallback_plan(
            state["user_message"],
            state["conversation_files"],
            rag_available,
        )
        return (
            plan,
            "fallback",
            f"Planner 调用失败：{exc}",
        )


# ========================================
# 4. Worker Agents
# ========================================

def _tool_event(
    name: str,
    arguments: dict,
    result: dict,
    latency_ms: float,
    agent_role: str,
    source: str,
) -> dict:
    return {
        "name": name,
        "arguments": arguments,
        "result": result,
        "latency_ms": round(
            latency_ms,
            2,
        ),
        "iteration": None,
        "parallel": True,
        "source": source,
        "agent_role": agent_role,
    }


def _run_researcher(
    task: dict,
    state: dict,
) -> dict:
    from backend.rag_bridge import execute_rag_tool

    arguments = {
        "query": (
            task["instruction"]
            + "\n\n用户原始问题："
            + state["user_message"]
        ),
        "top_k": 4,
    }

    started = time.perf_counter()
    result = execute_rag_tool(
        "search_knowledge_base",
        arguments,
    )
    latency_ms = (
        time.perf_counter() - started
    ) * 1000

    event = _tool_event(
        "search_knowledge_base",
        arguments,
        result,
        latency_ms,
        "researcher",
        "rag",
    )

    if not (
        isinstance(result, dict)
        and result.get("success")
        and result.get("matches")
    ):
        return {
            "task_id": task["id"],
            "agent": "researcher",
            "success": False,
            "answer": (
                "Researcher 没有从本地 RAG 知识库取得足够证据。"
            ),
            "tool_events": [event],
            "error": (
                result.get("error", "没有检索结果")
                if isinstance(result, dict)
                else "没有检索结果"
            ),
        }

    evidence = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        default=str,
    )[:18000]

    answer = _call_model_once(
        [
            {
                "role": "system",
                "content": (
                    "You are the Researcher agent. Use only the supplied RAG evidence. "
                    "Extract findings relevant to your assigned subtask. Mention source file names. "
                    "Do not synthesize the whole user's final answer and do not invent missing evidence."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"分配给你的子任务：\n{task['instruction']}\n\n"
                    f"用户原始问题：\n{state['user_message']}\n\n"
                    f"RAG 证据：\n{evidence}"
                ),
            },
        ],
        thinking=state["thinking"],
    )

    return {
        "task_id": task["id"],
        "agent": "researcher",
        "success": True,
        "answer": answer,
        "tool_events": [event],
        "error": None,
    }


def _run_data_analyst(
    task: dict,
    state: dict,
) -> dict:
    from backend.tool_runtime import execute_tool_with_policy

    selected_file = select_csv_file(
        state["user_message"],
        state["conversation_files"],
    )

    if not selected_file:
        return {
            "task_id": task["id"],
            "agent": "data_analyst",
            "success": False,
            "answer": "Data Analyst 没有找到当前对话中的 CSV 文件。",
            "tool_events": [],
            "error": "missing_csv",
        }

    arguments = {
        "relative_path": selected_file,
    }

    started = time.perf_counter()
    result = execute_tool_with_policy(
        "analyze_csv",
        arguments,
    )
    latency_ms = (
        time.perf_counter() - started
    ) * 1000

    event = _tool_event(
        "analyze_csv",
        arguments,
        result,
        latency_ms,
        "data_analyst",
        "native",
    )

    if not (
        isinstance(result, dict)
        and result.get("success", True)
    ):
        return {
            "task_id": task["id"],
            "agent": "data_analyst",
            "success": False,
            "answer": "Data Analyst 的 CSV 工具执行失败。",
            "tool_events": [event],
            "error": (
                result.get("error", "CSV 分析失败")
                if isinstance(result, dict)
                else "CSV 分析失败"
            ),
        }

    evidence = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        default=str,
    )[:18000]

    answer = _call_model_once(
        [
            {
                "role": "system",
                "content": (
                    "You are the Data Analyst agent. Interpret the supplied CSV tool result. "
                    "Focus only on the assigned subtask. Never invent values absent from the tool output. "
                    "State the analyzed file name and the important statistics clearly."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"分配给你的子任务：\n{task['instruction']}\n\n"
                    f"用户原始问题：\n{state['user_message']}\n\n"
                    f"CSV：{selected_file}\n\n"
                    f"工具结果：\n{evidence}"
                ),
            },
        ],
        thinking=state["thinking"],
    )

    return {
        "task_id": task["id"],
        "agent": "data_analyst",
        "success": True,
        "answer": answer,
        "tool_events": [event],
        "error": None,
    }


def _run_generalist(
    task: dict,
    state: dict,
) -> dict:
    answer = _call_model_once(
        [
            {
                "role": "system",
                "content": (
                    "You are the Generalist worker inside a multi-agent system. "
                    "Solve only your assigned subtask. Be concise and factual. "
                    "Do not pretend you used RAG or CSV tools if they were not provided to you."
                ),
            },
            *_normalise_history(
                state.get("history") or []
            ),
            {
                "role": "user",
                "content": (
                    f"分配给你的子任务：\n{task['instruction']}\n\n"
                    f"用户原始问题：\n{state['user_message']}"
                ),
            },
        ],
        thinking=state["thinking"],
    )

    return {
        "task_id": task["id"],
        "agent": "generalist",
        "success": True,
        "answer": answer,
        "tool_events": [],
        "error": None,
    }


def _run_worker(
    task: dict,
    state: dict,
) -> dict:
    agent = task["agent"]

    try:
        if agent == "researcher":
            return _run_researcher(
                task,
                state,
            )

        if agent == "data_analyst":
            return _run_data_analyst(
                task,
                state,
            )

        return _run_generalist(
            task,
            state,
        )

    except Exception as exc:
        return {
            "task_id": task["id"],
            "agent": agent,
            "success": False,
            "answer": (
                f"{AGENT_LABELS.get(agent, agent)} 执行过程中出现异常。"
            ),
            "tool_events": [],
            "error": str(exc),
        }


# ========================================
# 5. Reviewer
# ========================================

def _reviewer_messages(
    state: dict,
) -> list:
    compact_results = []

    for result in state["worker_results"]:
        compact_results.append(
            {
                "task_id": result["task_id"],
                "agent": result["agent"],
                "success": result["success"],
                "answer": result["answer"],
                "error": result.get("error"),
            }
        )

    return [
        {
            "role": "system",
            "content": (
                "You are the Reviewer agent and final synthesizer. "
                "You receive outputs from specialized worker agents. "
                "Check whether their claims actually address the user's request, preserve factual/tool evidence, "
                "and produce one coherent final answer. If a worker failed, explicitly account for the limitation. "
                "Do not claim that you personally called tools. Do not invent evidence beyond worker outputs."
            ),
        },
        {
            "role": "user",
            "content": (
                f"用户原始请求：\n{state['user_message']}\n\n"
                f"Planner 计划：\n{json.dumps(state['plan'], ensure_ascii=False, indent=2)}\n\n"
                "Worker 输出：\n"
                f"{json.dumps(compact_results, ensure_ascii=False, indent=2)}"
            ),
        },
    ]


# ========================================
# 6. Streaming Orchestrator
# ========================================

def run_multi_agent_stream(
    user_message: str,
    conversation_files=None,
    history=None,
    thinking: bool = False,
):
    state = create_multi_agent_state(
        user_message=user_message,
        conversation_files=conversation_files,
        history=history,
        thinking=thinking,
    )

    run_started = time.perf_counter()

    log_event(
        "multi_agent.run.start",
        component="multi_agent",
        trace_id=state["run_id"],
        status="running",
        details={
            "model": MODEL_NAME,
            "provider": get_chat_provider().provider_name,
            "thinking": thinking,
        },
    )

    yield {
        "type": "multi_agent_start",
        "run_id": state["run_id"],
    }

    # ------------------------------------
    # Planner
    # ------------------------------------
    yield {
        "type": "planner_start",
        "agent": "planner",
        "label": AGENT_LABELS["planner"],
    }

    plan, plan_source, raw_plan = build_plan(
        state
    )
    state["plan"] = plan
    state["plan_source"] = plan_source

    yield {
        "type": "planner_done",
        "agent": "planner",
        "label": AGENT_LABELS["planner"],
        "plan": plan,
        "source": plan_source,
        "raw": raw_plan,
    }

    tasks = list(plan.get("tasks") or [])

    if not tasks:
        raise RuntimeError(
            "Planner 没有生成任何 Worker 任务。"
        )

    # ------------------------------------
    # Worker Pool
    # ------------------------------------
    yield {
        "type": "worker_batch_start",
        "count": len(tasks),
        "parallel": len(tasks) > 1,
    }

    # 先把每个 Worker 的角色和任务显示给 UI。
    for task in tasks:
        yield {
            "type": "worker_start",
            "task": task,
            "agent": task["agent"],
            "label": AGENT_LABELS.get(
                task["agent"],
                task["agent"],
            ),
        }

        if task["agent"] == "researcher":
            yield {
                "type": "worker_tool_start",
                "task_id": task["id"],
                "agent": task["agent"],
                "name": "search_knowledge_base",
                "source": "rag",
            }

        elif task["agent"] == "data_analyst":
            yield {
                "type": "worker_tool_start",
                "task_id": task["id"],
                "agent": task["agent"],
                "name": "analyze_csv",
                "source": "native",
            }

    result_by_task = {}

    max_workers = min(
        MAX_WORKERS,
        len(tasks),
    )

    with ThreadPoolExecutor(
        max_workers=max_workers
    ) as executor:
        future_map = {
            executor.submit(
                _run_worker,
                task,
                state,
            ): task
            for task in tasks
        }

        # 谁先完成，UI 就先看到谁的结果。
        for future in as_completed(
            future_map
        ):
            task = future_map[future]
            result = future.result()
            result_by_task[task["id"]] = result

            for tool_event in result.get(
                "tool_events",
                [],
            ):
                state["tool_events"].append(
                    tool_event
                )

                yield {
                    "type": "worker_tool_result",
                    "task_id": task["id"],
                    "agent": task["agent"],
                    "tool": tool_event,
                }

            yield {
                "type": "worker_done",
                "task_id": task["id"],
                "agent": task["agent"],
                "label": AGENT_LABELS.get(
                    task["agent"],
                    task["agent"],
                ),
                "success": result["success"],
                "answer": result["answer"],
                "error": result.get("error"),
            }

    # 保持 Planner 原始任务顺序，方便 Reviewer 理解。
    state["worker_results"] = [
        result_by_task[task["id"]]
        for task in tasks
    ]

    yield {
        "type": "worker_batch_done",
        "count": len(tasks),
    }

    # ------------------------------------
    # Reviewer / Final Synthesizer
    # ------------------------------------
    yield {
        "type": "reviewer_start",
        "agent": "reviewer",
        "label": AGENT_LABELS["reviewer"],
    }

    answer_parts = []

    for chunk in _stream_model(
        _reviewer_messages(state),
        thinking=state["thinking"],
    ):
        if chunk["type"] == "thinking":
            yield {
                "type": "reviewer_thinking",
                "content": chunk["content"],
            }
        else:
            answer_parts.append(
                chunk["content"]
            )
            yield {
                "type": "reviewer_content",
                "content": chunk["content"],
            }

    state["final_answer"] = "".join(
        answer_parts
    ).strip()

    if not state["final_answer"]:
        state["final_answer"] = (
            "Reviewer 没有生成有效的最终回答。"
        )

    total_ms = (
        time.perf_counter() - run_started
    ) * 1000

    log_event(
        "multi_agent.run.done",
        component="multi_agent",
        trace_id=state["run_id"],
        status="ok",
        duration_ms=total_ms,
        details={
            "plan_source": state.get("plan_source"),
            "worker_count": len(state.get("worker_results", [])),
            "tool_calls": len(state.get("tool_events", [])),
        },
    )

    yield {
        "type": "multi_agent_done",
        "reply": state["final_answer"],
        "tools": state["tool_events"],
        "duration_ms": round(total_ms, 2),
        "state": {
            "run_id": state["run_id"],
            "plan_source": state["plan_source"],
            "task_count": len(tasks),
            "worker_agents": [
                task["agent"]
                for task in tasks
            ],
        },
    }


def get_multi_agent_graph_text() -> str:
    return (
        "User\n"
        "  ↓\n"
        "Planner\n"
        "  ↓  task decomposition\n"
        "  ├─ Researcher ─────→ RAG Retriever ─┐\n"
        "  ├─ Data Analyst ───→ CSV Tool ──────┼→ Reviewer → Final Answer\n"
        "  └─ Generalist ───────────────────────┘\n"
        "\n"
        "多个互不依赖的 Worker 由 Orchestrator 并行调度。"
    )
