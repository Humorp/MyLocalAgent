# ========================================
# MyLocalAgent v1.9
# RAG <-> Agent Tool Bridge
# ========================================

from backend.rag_manager import (
    DEFAULT_TOP_K,
    MAX_TOP_K,
    search_knowledge_base,
)


RAG_TOOL_NAME = "search_knowledge_base"

RAG_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": RAG_TOOL_NAME,
            "description": (
                "Search MyLocalAgent's persistent local RAG knowledge base. "
                "Use this tool when the user asks about documents that were added "
                "to the knowledge base, or when answering requires evidence from "
                "those indexed documents. Return the retrieved source chunks and "
                "their similarity scores; do not invent document content."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "A focused semantic search query describing the information needed."
                        ),
                    },
                    "top_k": {
                        "type": "integer",
                        "description": (
                            f"How many chunks to retrieve, from 1 to {MAX_TOP_K}."
                        ),
                        "minimum": 1,
                        "maximum": MAX_TOP_K,
                    },
                },
                "required": [
                    "query",
                ],
            },
        },
    }
]


def is_rag_tool(
    tool_name: str,
) -> bool:
    return tool_name == RAG_TOOL_NAME


def execute_rag_tool(
    tool_name: str,
    arguments: dict,
) -> dict:
    if not is_rag_tool(
        tool_name
    ):
        return {
            "success": False,
            "error_type": "unknown_rag_tool",
            "error": f"未知 RAG Tool：{tool_name}",
        }

    query = arguments.get(
        "query",
        "",
    )
    top_k = arguments.get(
        "top_k",
        DEFAULT_TOP_K,
    )

    try:
        return search_knowledge_base(
            query=query,
            top_k=top_k,
        )
    except Exception as exc:
        return {
            "success": False,
            "error_type": "rag_runtime_error",
            "error": str(exc),
        }
