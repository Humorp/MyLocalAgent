# ========================================
# MyLocalAgent v2.4
# Offline Evaluation smoke test
# ========================================

from backend.evaluation_engine import (
    get_eval_suites,
    get_suite_cases,
    score_case,
    summarize_report,
)


def _tool(name, result, parallel=False):
    return {
        "name": name,
        "arguments": {},
        "result": result,
        "latency_ms": 1.2,
        "iteration": 1,
        "parallel": parallel,
    }


def main():
    print("=== MyLocalAgent v2.4 Evaluation smoke test ===")

    print("\n[1/4] Loading eval suites...")
    suites = get_eval_suites()
    assert "core" in suites
    core_cases = get_suite_cases("core")
    assert len(core_cases) >= 3
    print("PASS: core suite loaded", [item["id"] for item in core_cases])

    print("\n[2/4] Checking exact calculator scoring...")
    case = next(item for item in core_cases if item["id"] == "calculator_exact")
    result = {
        "status": "ok",
        "reply": "13579 × 24681 = 335,143,299",
        "iterations": 2,
        "duration_ms": 1200,
        "tool_events": [
            _tool("calculator", {"success": True, "result": 335143299})
        ],
    }
    score = score_case(case, result)
    assert score["deterministic_score"] >= 95
    print("PASS: deterministic score =", score["deterministic_score"])

    print("\n[3/4] Checking parallel tool scoring...")
    case = next(item for item in core_cases if item["id"] == "parallel_calculators")
    result2 = {
        "status": "ok",
        "reply": "83810205；55555",
        "iterations": 2,
        "duration_ms": 1400,
        "tool_events": [
            _tool("calculator", {"success": True, "result": 83810205}, True),
            _tool("calculator", {"success": True, "result": 55555}, True),
        ],
    }
    score2 = score_case(case, result2)
    assert score2["deterministic_score"] >= 95
    print("PASS: parallel score =", score2["deterministic_score"])

    print("\n[4/4] Checking failure detection + summary...")
    bad = {
        "status": "ok",
        "reply": "我猜结果大约是 3 亿。",
        "iterations": 1,
        "duration_ms": 500,
        "tool_events": [],
    }
    bad_score = score_case(
        next(item for item in core_cases if item["id"] == "calculator_exact"),
        bad,
    )
    assert bad_score["deterministic_score"] < 80

    summary = summarize_report([
        {"passed": True, "final_score": 100, "duration_ms": 1000, "iterations": 2, "tool_events": result["tool_events"]},
        {"passed": False, "final_score": 50, "duration_ms": 500, "iterations": 1, "tool_events": []},
    ])
    assert summary["pass_rate"] == 50.0
    assert summary["average_score"] == 75.0
    print("PASS: bad run detected; summary =", summary)

    print("\n=== PASS: v2.4 Agent Evaluation runtime is ready ===")


if __name__ == "__main__":
    main()
