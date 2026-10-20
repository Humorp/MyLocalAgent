"""v2.5 framework comparison: LangGraph StateGraph.

This mirrors MyLocalAgent v1.10's hand-written State / Node / Edge / Conditional Routing.
"""
from __future__ import annotations

from typing import Literal, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph

from framework_comparison.common import model_settings


class WorkflowState(TypedDict):
    question: str
    route: str
    evidence: str
    answer: str


def route_task(state: WorkflowState) -> dict:
    q = state["question"].lower()
    route = "rag" if any(key in q for key in ["rag", "知识库", "dbscan"]) else "general"
    return {"route": route}


def choose_route(state: WorkflowState) -> Literal["rag_lookup", "general"]:
    return "rag_lookup" if state["route"] == "rag" else "general"


def rag_lookup(state: WorkflowState) -> dict:
    # For framework comparison only: deterministic evidence stands in for our real RAG tool.
    evidence = (
        "RAG = Retrieval-Augmented Generation. MyLocalAgent stores document chunks with "
        "embeddings, retrieves relevant chunks, and gives them to the LLM before generation."
    )
    return {"evidence": evidence}


def general(state: WorkflowState) -> dict:
    return {"evidence": "No external evidence was required for this request."}


def make_answer_node():
    chat_model, _, base_url = model_settings()
    llm = ChatOllama(
        model=chat_model,
        base_url=base_url,
        temperature=0,
    )

    def answer(state: WorkflowState) -> dict:
        response = llm.invoke(
            [
                SystemMessage(content="Answer concisely and use the supplied evidence."),
                HumanMessage(
                    content=(
                        f"Question: {state['question']}\n\n"
                        f"Evidence: {state['evidence']}"
                    )
                ),
            ]
        )
        return {"answer": str(response.content)}

    return answer


def build_graph():
    graph = StateGraph(WorkflowState)
    graph.add_node("route_task", route_task)
    graph.add_node("rag_lookup", rag_lookup)
    graph.add_node("general", general)
    graph.add_node("answer", make_answer_node())

    graph.add_edge(START, "route_task")
    graph.add_conditional_edges(
        "route_task",
        choose_route,
        {
            "rag_lookup": "rag_lookup",
            "general": "general",
        },
    )
    graph.add_edge("rag_lookup", "answer")
    graph.add_edge("general", "answer")
    graph.add_edge("answer", END)
    return graph.compile()


def main() -> None:
    app = build_graph()
    result = app.invoke(
        {
            "question": "请解释 RAG 为什么能让 Agent 使用私有知识库。",
            "route": "",
            "evidence": "",
            "answer": "",
        }
    )

    print("=== LangGraph Workflow ===")
    print("route =", result["route"])
    print("answer =", result["answer"])


if __name__ == "__main__":
    main()
