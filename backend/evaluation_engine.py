# ========================================
# MyLocalAgent v2.4
# Agent Evaluation / Benchmark Runtime
# ========================================

from __future__ import annotations

import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.message_protocol import (
    make_system_message,
    make_user_message,
)
from backend.model_providers import get_chat_provider
from backend.observability import log_event, new_trace_id
from backend.runtime_config import PROJECT_ROOT, get_runtime_config


DEFAULT_CASES_PATH = PROJECT_ROOT / "config" / "eval_cases.json"


def _evaluation_config() -> dict:
    config = get_runtime_config()
    return dict(config.get("evaluation", {}))


def _resolve_path(raw_path: str | Path, default: Path) -> Path:
    if not raw_path:
        return default
    path = Path(raw_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def get_cases_path() -> Path:
    config = _evaluation_config()
    return _resolve_path(
        config.get("cases_file", "config/eval_cases.json"),
        DEFAULT_CASES_PATH,
    )


def get_reports_dir() -> Path:
    config = _evaluation_config()
    path = _resolve_path(
        config.get("reports_dir", "data/evaluations"),
        PROJECT_ROOT / "data" / "evaluations",
    )
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_eval_definition(path: str | Path | None = None) -> dict:
    target = Path(path) if path else get_cases_path()
    if not target.is_absolute():
        target = PROJECT_ROOT / target

    if not target.exists():
        return {
            "version": "1",
            "suites": {},
            "cases": [],
        }

    data = json.loads(target.read_text(encoding="utf-8"))

    suites = data.get("suites") or {}
    cases = data.get("cases") or []

    if not isinstance(suites, dict):
        raise ValueError("eval_cases.json 的 suites 必须是对象。")
    if not isinstance(cases, list):
        raise ValueError("eval_cases.json 的 cases 必须是数组。")

    return {
        **data,
        "suites": suites,
        "cases": cases,
    }


def get_eval_suites() -> dict:
    return load_eval_definition().get("suites", {})


def get_eval_cases() -> list[dict]:
    return list(load_eval_definition().get("cases", []))


def get_suite_cases(suite_name: str) -> list[dict]:
    definition = load_eval_definition()
    suites = definition.get("suites", {})
    cases = definition.get("cases", [])

    suite = suites.get(suite_name)
    if suite is None:
        raise KeyError(f"未知评测套件：{suite_name}")

    case_ids = suite.get("case_ids", []) if isinstance(suite, dict) else suite
    case_ids = [str(item) for item in (case_ids or [])]
    by_id = {str(item.get("id")): item for item in cases if item.get("id")}

    selected = []
    for case_id in case_ids:
        case = by_id.get(case_id)
        if case is not None and case.get("enabled", True):
            selected.append(case)

    return selected


def _normalize_text(text: str) -> str:
    value = str(text or "").lower()
    value = value.replace(",", "").replace("，", "")
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _extract_tool_success(tool_event: dict) -> bool:
    result = tool_event.get("result")
    if isinstance(result, dict):
        if "success" in result:
            return bool(result.get("success"))
        if "error" in result or "error_type" in result:
            return False
    return True


def _actual_tool_counts(tool_events: list[dict]) -> Counter:
    return Counter(
        str(item.get("name"))
        for item in tool_events
        if item.get("name")
    )


def _score_tool_selection(case: dict, tool_events: list[dict]) -> tuple[float, dict]:
    requirements = case.get("requirements", {}) or {}
    expected_counts = requirements.get("expected_tool_counts") or {}
    forbidden_tools = [str(x) for x in requirements.get("forbidden_tools", [])]
    max_tool_calls = requirements.get("max_tool_calls")
    min_tool_calls = requirements.get("min_tool_calls")
    require_parallel = bool(requirements.get("require_parallel", False))

    actual_counts = _actual_tool_counts(tool_events)
    tool_call_count = len(tool_events)

    expected_scores = []
    for tool_name, required_count in expected_counts.items():
        required_count = max(0, int(required_count))
        actual_count = int(actual_counts.get(str(tool_name), 0))
        if required_count == 0:
            expected_scores.append(1.0 if actual_count == 0 else 0.0)
        else:
            expected_scores.append(min(actual_count / required_count, 1.0))

    expected_score = (
        sum(expected_scores) / len(expected_scores)
        if expected_scores
        else 1.0
    )

    forbidden_hits = {
        name: int(actual_counts.get(name, 0))
        for name in forbidden_tools
        if actual_counts.get(name, 0) > 0
    }
    forbidden_score = 1.0 if not forbidden_hits else 0.0

    limit_checks = []
    if max_tool_calls is not None:
        limit_checks.append(tool_call_count <= int(max_tool_calls))
    if min_tool_calls is not None:
        limit_checks.append(tool_call_count >= int(min_tool_calls))
    limit_score = 1.0 if all(limit_checks) else 0.0 if limit_checks else 1.0

    parallel_score = 1.0
    if require_parallel:
        parallel_score = 1.0 if (
            tool_call_count >= 2
            and all(bool(item.get("parallel")) for item in tool_events[:2])
        ) else 0.0

    score = (
        0.60 * expected_score
        + 0.20 * forbidden_score
        + 0.10 * limit_score
        + 0.10 * parallel_score
    )

    return round(score, 4), {
        "actual_tool_counts": dict(actual_counts),
        "tool_call_count": tool_call_count,
        "expected_score": round(expected_score, 4),
        "forbidden_score": forbidden_score,
        "forbidden_hits": forbidden_hits,
        "limit_score": limit_score,
        "parallel_score": parallel_score,
    }


def _score_answer(case: dict, reply: str) -> tuple[float, dict]:
    requirements = case.get("requirements", {}) or {}
    normalized_reply = _normalize_text(reply)

    checks: list[tuple[str, bool]] = []

    for item in requirements.get("required_substrings", []) or []:
        expected = _normalize_text(item)
        checks.append((f"contains:{item}", expected in normalized_reply))

    any_groups = requirements.get("required_any_substrings", []) or []
    for index, group in enumerate(any_groups, start=1):
        options = group if isinstance(group, list) else [group]
        passed = any(_normalize_text(item) in normalized_reply for item in options)
        checks.append((f"contains_any_{index}", passed))

    answer_regex = requirements.get("answer_regex")
    if answer_regex:
        try:
            passed = re.search(str(answer_regex), str(reply or ""), flags=re.I | re.S) is not None
        except re.error:
            passed = False
        checks.append(("answer_regex", passed))

    exact_answer = requirements.get("exact_answer")
    if exact_answer is not None:
        checks.append((
            "exact_answer",
            _normalize_text(reply) == _normalize_text(exact_answer),
        ))

    if not checks:
        return 1.0, {"checks": [], "passed": 0, "total": 0}

    passed_count = sum(1 for _, passed in checks if passed)
    score = passed_count / len(checks)

    return round(score, 4), {
        "checks": [
            {"name": name, "passed": passed}
            for name, passed in checks
        ],
        "passed": passed_count,
        "total": len(checks),
    }


def _score_efficiency(case: dict, result: dict) -> tuple[float, dict]:
    requirements = case.get("requirements", {}) or {}
    checks: list[tuple[str, bool]] = []

    max_iterations = requirements.get("max_iterations")
    if max_iterations is not None:
        checks.append(("max_iterations", int(result.get("iterations", 0)) <= int(max_iterations)))

    max_latency_ms = requirements.get("max_latency_ms")
    if max_latency_ms is not None:
        checks.append(("max_latency_ms", float(result.get("duration_ms", 0.0)) <= float(max_latency_ms)))

    max_tool_calls = requirements.get("max_tool_calls")
    if max_tool_calls is not None:
        checks.append(("max_tool_calls", len(result.get("tool_events", [])) <= int(max_tool_calls)))

    if not checks:
        return 1.0, {"checks": []}

    score = sum(1 for _, passed in checks if passed) / len(checks)
    return round(score, 4), {
        "checks": [
            {"name": name, "passed": passed}
            for name, passed in checks
        ]
    }


def score_case(case: dict, run_result: dict) -> dict:
    execution_score = 1.0 if run_result.get("status") == "ok" else 0.0
    tool_score, tool_detail = _score_tool_selection(case, run_result.get("tool_events", []))
    answer_score, answer_detail = _score_answer(case, run_result.get("reply", ""))
    efficiency_score, efficiency_detail = _score_efficiency(case, run_result)

    weights = {
        "execution": 0.10,
        "tool_selection": 0.40,
        "answer": 0.35,
        "efficiency": 0.15,
    }
    weights.update(case.get("weights", {}) or {})

    weight_total = sum(max(0.0, float(v)) for v in weights.values()) or 1.0
    deterministic_score = 100.0 * (
        execution_score * float(weights["execution"])
        + tool_score * float(weights["tool_selection"])
        + answer_score * float(weights["answer"])
        + efficiency_score * float(weights["efficiency"])
    ) / weight_total

    return {
        "deterministic_score": round(deterministic_score, 2),
        "components": {
            "execution": round(execution_score, 4),
            "tool_selection": tool_score,
            "answer": answer_score,
            "efficiency": efficiency_score,
        },
        "details": {
            "tool_selection": tool_detail,
            "answer": answer_detail,
            "efficiency": efficiency_detail,
        },
    }


def _strip_json_fence(text: str) -> str:
    value = str(text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.I)
        value = re.sub(r"\s*```$", "", value)
    return value.strip()


def judge_answer_with_llm(case: dict, run_result: dict) -> dict:
    provider = get_chat_provider()

    judge_prompt = {
        "task": case.get("prompt", ""),
        "requirements": case.get("requirements", {}),
        "agent_answer": run_result.get("reply", ""),
        "tool_calls": [
            {
                "name": item.get("name"),
                "arguments": item.get("arguments"),
                "success": _extract_tool_success(item),
            }
            for item in run_result.get("tool_events", [])
        ],
    }

    messages = [
        make_system_message(
            "You are an evaluator for an AI agent. "
            "Return JSON only. Score the answer from 0 to 100 using: "
            "correctness, instruction_following, grounding in tool results, and completeness. "
            "Do not reward unsupported claims. "
            "Schema: {\"score\": number, \"reason\": string}."
        ),
        make_user_message(
            json.dumps(judge_prompt, ensure_ascii=False)
        ),
    ]

    try:
        message = provider.chat(
            messages=messages,
            tools=None,
            thinking=False,
        )
        raw = _strip_json_fence(message.get("content", ""))
        parsed = json.loads(raw)
        score = max(0.0, min(100.0, float(parsed.get("score", 0))))
        return {
            "ok": True,
            "score": round(score, 2),
            "reason": str(parsed.get("reason", "")),
            "raw": raw,
        }
    except Exception as exc:
        return {
            "ok": False,
            "score": None,
            "reason": f"LLM Judge 失败：{exc}",
        }


def run_eval_case(case: dict, use_llm_judge: bool = False) -> dict:
    # 延迟导入，避免“只想读取/评分评测文件”时就初始化整个 Agent Runtime。
    from backend.local_agent import run_local_agent_stream

    prompt = str(case.get("prompt", ""))
    if not prompt:
        raise ValueError("评测 case 缺少 prompt。")

    started = time.perf_counter()
    tool_events: list[dict] = []
    reply = ""
    trace_id = None
    iterations = 0
    status = "ok"
    error = None
    runtime_duration_ms = None

    try:
        stream = run_local_agent_stream(
            user_message=prompt,
            protocol_history=[],
            thinking=bool(case.get("thinking", False)),
            max_iterations=int(
                case.get("max_iterations")
                or case.get("requirements", {}).get("max_iterations")
                or get_runtime_config()["agent"]["max_iterations"]
            ),
        )

        for event in stream:
            event_type = event.get("type")

            if event_type == "runtime_trace":
                trace_id = event.get("trace_id")
            elif event_type == "round_start":
                iterations = max(iterations, int(event.get("iteration", 0)))
            elif event_type == "tool_result":
                tool = event.get("tool")
                if isinstance(tool, dict):
                    tool_events.append(tool)
            elif event_type == "done":
                reply = str(event.get("reply", ""))
                trace_id = event.get("trace_id") or trace_id
                runtime_duration_ms = event.get("duration_ms")
                if event.get("tools") and not tool_events:
                    tool_events = list(event.get("tools") or [])

    except Exception as exc:
        status = "error"
        error = str(exc)

    wall_duration_ms = (time.perf_counter() - started) * 1000

    run_result = {
        "case_id": case.get("id"),
        "name": case.get("name") or case.get("id"),
        "prompt": prompt,
        "tags": case.get("tags", []),
        "status": status,
        "error": error,
        "reply": reply,
        "trace_id": trace_id,
        "iterations": iterations,
        "tool_events": tool_events,
        "actual_tools": [item.get("name") for item in tool_events],
        "tool_success_rate": round(
            (
                sum(1 for item in tool_events if _extract_tool_success(item))
                / len(tool_events)
            ) if tool_events else 1.0,
            4,
        ),
        "duration_ms": round(float(runtime_duration_ms or wall_duration_ms), 2),
        "wall_duration_ms": round(wall_duration_ms, 2),
    }

    scoring = score_case(case, run_result)
    run_result["scoring"] = scoring

    judge = None
    final_score = scoring["deterministic_score"]

    if use_llm_judge and status == "ok":
        judge = judge_answer_with_llm(case, run_result)
        judge_weight = float(_evaluation_config().get("judge_weight", 0.30))
        judge_weight = min(max(judge_weight, 0.0), 1.0)

        if judge.get("ok") and judge.get("score") is not None:
            final_score = (
                (1.0 - judge_weight) * scoring["deterministic_score"]
                + judge_weight * float(judge["score"])
            )

    run_result["llm_judge"] = judge
    run_result["final_score"] = round(final_score, 2)

    pass_score = float(
        case.get("pass_score")
        or _evaluation_config().get("pass_score", 80)
    )
    run_result["pass_score"] = pass_score
    run_result["passed"] = (
        status == "ok"
        and run_result["final_score"] >= pass_score
    )

    return run_result


def summarize_report(results: list[dict]) -> dict:
    total = len(results)
    passed = sum(1 for item in results if item.get("passed"))
    scores = [float(item.get("final_score", 0.0)) for item in results]
    durations = [float(item.get("duration_ms", 0.0)) for item in results]
    tool_events = [
        tool
        for item in results
        for tool in item.get("tool_events", [])
    ]

    tool_success = sum(1 for item in tool_events if _extract_tool_success(item))

    return {
        "total_cases": total,
        "passed_cases": passed,
        "failed_cases": total - passed,
        "pass_rate": round((passed / total * 100.0) if total else 0.0, 2),
        "average_score": round((sum(scores) / total) if total else 0.0, 2),
        "average_duration_ms": round((sum(durations) / total) if total else 0.0, 2),
        "total_tool_calls": len(tool_events),
        "tool_success_rate": round(
            (tool_success / len(tool_events) * 100.0) if tool_events else 100.0,
            2,
        ),
        "average_iterations": round(
            (sum(int(item.get("iterations", 0)) for item in results) / total)
            if total else 0.0,
            2,
        ),
    }


def save_report(report: dict) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suite = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(report.get("suite", "suite")))
    path = get_reports_dir() / f"eval_{timestamp}_{suite}.json"
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def run_evaluation_suite(
    suite_name: str,
    *,
    use_llm_judge: bool = False,
    save: bool = True,
) -> dict:
    cases = get_suite_cases(suite_name)
    if not cases:
        raise ValueError(f"评测套件 {suite_name!r} 没有启用的 case。")

    eval_trace_id = new_trace_id("eval")
    started = time.perf_counter()

    log_event(
        "evaluation.suite.start",
        component="evaluation",
        trace_id=eval_trace_id,
        status="running",
        details={
            "suite": suite_name,
            "case_count": len(cases),
            "llm_judge": use_llm_judge,
        },
    )

    results = []
    for case in cases:
        results.append(
            run_eval_case(
                case,
                use_llm_judge=use_llm_judge,
            )
        )

    total_ms = (time.perf_counter() - started) * 1000
    summary = summarize_report(results)

    report = {
        "schema_version": "2.4",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "suite": suite_name,
        "trace_id": eval_trace_id,
        "chat_provider": get_runtime_config()["model"]["chat_provider"],
        "chat_model": get_runtime_config()["model"]["chat_model"],
        "llm_judge_enabled": use_llm_judge,
        "duration_ms": round(total_ms, 2),
        "summary": summary,
        "results": results,
    }

    report_path = None
    if save:
        report_path = save_report(report)
        report["report_path"] = str(report_path)

    log_event(
        "evaluation.suite.done",
        component="evaluation",
        trace_id=eval_trace_id,
        status="ok",
        duration_ms=total_ms,
        details={
            "suite": suite_name,
            "pass_rate": summary["pass_rate"],
            "average_score": summary["average_score"],
            "report_path": str(report_path) if report_path else None,
        },
    )

    return report


def list_reports(limit: int = 10) -> list[dict]:
    directory = get_reports_dir()
    files = sorted(
        directory.glob("eval_*.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )[:max(1, int(limit))]

    reports = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        reports.append({
            "path": str(path),
            "name": path.name,
            "created_at": data.get("created_at"),
            "suite": data.get("suite"),
            "summary": data.get("summary", {}),
        })
    return reports
