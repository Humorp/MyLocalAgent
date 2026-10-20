# ========================================
# MyLocalAgent v1.11
# Multi-Agent offline smoke test
# ========================================

from backend.multi_agent_engine import (
    build_fallback_plan,
    get_multi_agent_graph_text,
    normalize_plan,
    select_csv_file,
)


def main():
    print("=== MyLocalAgent v1.11 Multi-Agent smoke test ===")

    print("\n[1/4] Checking fallback planner for mixed RAG + CSV task...")
    plan = build_fallback_plan(
        "请根据知识库解释 DBSCAN，同时分析 experiment.csv 的缺失值和统计信息。",
        ["uploads/demo/experiment.csv"],
        rag_available=True,
    )
    agents = [
        task["agent"]
        for task in plan["tasks"]
    ]
    assert "researcher" in agents
    assert "data_analyst" in agents
    print("PASS:", agents)

    print("\n[2/4] Checking simple request routes to Generalist...")
    plan = build_fallback_plan(
        "请解释 Agent 和 Workflow 有什么区别。",
        [],
        rag_available=False,
    )
    assert plan["tasks"][0]["agent"] == "generalist"
    print("PASS: generalist")

    print("\n[3/4] Checking Planner output validation...")
    normalized = normalize_plan(
        {
            "reason": "test",
            "tasks": [
                {
                    "agent": "researcher",
                    "instruction": "检索资料",
                },
                {
                    "agent": "unknown_agent",
                    "instruction": "不应该被接受",
                },
                {
                    "agent": "researcher",
                    "instruction": "重复角色也应被过滤",
                },
            ],
        },
        "测试",
        [],
        rag_available=True,
    )
    assert len(normalized["tasks"]) == 1
    assert normalized["tasks"][0]["agent"] == "researcher"
    print("PASS: invalid / duplicate workers filtered")

    print("\n[4/4] Checking CSV file selection and graph description...")
    selected = select_csv_file(
        "请分析 b.csv",
        [
            "uploads/a.csv",
            "uploads/b.csv",
        ],
    )
    assert selected.endswith("b.csv")
    graph = get_multi_agent_graph_text()
    assert "Planner" in graph
    assert "Reviewer" in graph
    print("PASS: selected", selected)

    print("\n=== PASS: v1.11 Multi-Agent orchestration is ready ===")


if __name__ == "__main__":
    main()
