# ========================================
# MyLocalAgent v1.10 Workflow Smoke Test
# ========================================

from backend.workflow_engine import (
    WORKFLOW_GRAPH,
    classify_route,
    create_workflow_state,
    resolve_next_node,
)


def main():
    print("=== MyLocalAgent v1.10 Workflow smoke test ===")

    print("\n[1/4] Checking RAG route...")
    route, reason = classify_route(
        "请根据我的 RAG 知识库回答 DBSCAN 是什么",
        [],
    )
    assert route == "rag", (route, reason)
    print("PASS:", route, "-", reason)

    print("\n[2/4] Checking CSV route...")
    route, reason = classify_route(
        "请分析 experiment.csv 的缺失值和统计信息",
        ["experiment.csv"],
    )
    assert route == "csv", (route, reason)
    print("PASS:", route, "-", reason)

    print("\n[3/4] Checking general route...")
    route, reason = classify_route(
        "请解释 Agent 和 Workflow 的区别",
        [],
    )
    assert route == "general", (route, reason)
    print("PASS:", route, "-", reason)

    print("\n[4/4] Checking graph transitions...")
    state = create_workflow_state(
        "请根据知识库回答 MCP 是什么"
    )
    assert resolve_next_node("START", state) == "route_task"
    state["route"] = "rag"
    assert resolve_next_node("route_task", state) == "rag_retrieve"
    state["error"] = None
    assert resolve_next_node("rag_retrieve", state) == "compose_answer"
    state["final_answer"] = "test"
    state["validation_passed"] = True
    assert resolve_next_node("validate_output", state) == "END"
    assert "route_task" in WORKFLOW_GRAPH
    print("PASS: graph topology and conditional edges are valid")

    print("\n=== PASS: v1.10 Workflow / State Machine is ready ===")


if __name__ == "__main__":
    main()
