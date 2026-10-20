"""v2.5 framework comparison: LlamaIndex RAG.

Maps MyLocalAgent's hand-written Chunk -> Embedding -> Vector Retrieval -> LLM pipeline
onto LlamaIndex's Document -> VectorStoreIndex -> QueryEngine abstractions.
"""
from __future__ import annotations

from pathlib import Path

from llama_index.core import Document, Settings, VectorStoreIndex
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.llms.ollama import Ollama

from framework_comparison.common import model_settings


DATA_PATH = Path(__file__).resolve().parent / "data" / "framework_notes.txt"


def main() -> None:
    chat_model, embedding_model, base_url = model_settings()

    Settings.llm = Ollama(
        model=chat_model,
        base_url=base_url,
        request_timeout=300.0,
        context_window=8192,
    )
    Settings.embed_model = OllamaEmbedding(
        model_name=embedding_model,
        base_url=base_url,
    )

    text = DATA_PATH.read_text(encoding="utf-8")
    documents = [
        Document(
            text=text,
            metadata={"source": DATA_PATH.name},
        )
    ]

    index = VectorStoreIndex.from_documents(documents, show_progress=True)
    query_engine = index.as_query_engine(similarity_top_k=2)

    question = "MyLocalAgent 中 Agent、Workflow 和 RAG 分别负责什么？"
    response = query_engine.query(question)

    print("=== LlamaIndex RAG ===")
    print(response)
    print("\nSource nodes:")
    for node in getattr(response, "source_nodes", [])[:3]:
        print(f"- score={getattr(node, 'score', None)}")
        print(str(node.node.get_content())[:300])


if __name__ == "__main__":
    main()
