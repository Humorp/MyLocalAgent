# ========================================
# MyLocalAgent v1.9 RAG Smoke Test
# ========================================

import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(
        0,
        str(PROJECT_ROOT),
    )

import backend.rag_manager as rag


def main() -> None:
    print("=== MyLocalAgent v1.9 RAG smoke test ===")
    print()

    print("[1/4] Checking Ollama embedding backend...")
    embedding_status = rag.check_embedding_backend()

    if not embedding_status["ok"]:
        print("FAIL: embedding backend is not ready")
        print("model:", embedding_status["model"])
        print("endpoint:", embedding_status["endpoint"])
        print("error:", embedding_status.get("error"))
        print()
        print(
            "Run: ollama pull qwen3-embedding:0.6b"
        )
        raise SystemExit(1)

    print(
        "PASS: embedding model =",
        embedding_status["model"],
    )
    print(
        "dimension =",
        embedding_status["dimension"],
    )
    print()

    print("[2/4] Checking chunker...")
    sample_text = (
        "MyLocalAgent 是一个本地 AI Agent 学习项目。\n\n"
        "它包含 Agent Runtime、Tool Calling、MCP 和本地模型。\n\n"
        "RAG 会把文档切成 Chunk，生成 Embedding，再通过向量相似度检索。"
    )

    chunks = rag.chunk_text(
        sample_text,
        chunk_size=55,
        overlap=10,
    )

    if len(chunks) < 2:
        print("FAIL: chunker did not split the sample text")
        raise SystemExit(1)

    print(
        f"PASS: chunker created {len(chunks)} chunks"
    )
    print()

    print("[3/4] Building a temporary vector store...")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)

        # 把 RAG Manager 临时指向测试目录，
        # 避免污染正式知识库。
        rag.RAG_ROOT = tmp_root
        rag.RAG_SOURCE_DIR = tmp_root / "sources"
        rag.RAG_DB_PATH = tmp_root / "knowledge_base.db"

        document = (
            "雷达信号处理中，DBSCAN 是一种基于密度的聚类算法。\n\n"
            "MyLocalAgent 当前使用 Qwen 本地模型，并通过 Ollama 提供模型服务。\n\n"
            "Model Context Protocol（MCP）用于连接标准化的外部工具和数据源。"
        )

        ingest_result = rag.ingest_bytes(
            "rag_smoke.txt",
            document.encode("utf-8"),
            chunk_size=70,
            overlap=15,
        )

        if not ingest_result.get("success"):
            print("FAIL: ingest failed")
            print(ingest_result)
            raise SystemExit(1)

        print(
            "PASS: indexed",
            ingest_result["chunk_count"],
            "chunks",
        )
        print()

        print("[4/4] Searching the temporary knowledge base...")

        search_result = rag.search_knowledge_base(
            "MCP 是用来做什么的？",
            top_k=3,
        )

        if not search_result.get("success"):
            print("FAIL: search failed")
            print(search_result)
            raise SystemExit(1)

        matches = search_result.get(
            "matches",
            [],
        )

        if not matches:
            print("FAIL: no retrieval result")
            raise SystemExit(1)

        print("PASS: retrieval returned:")
        for item in matches:
            print(
                f"  score={item['score']} "
                f"source={item['source']} "
                f"chunk={item['chunk_index']}"
            )
            print(
                "  ",
                item["content"].replace("\n", " ")[:120],
            )

    print()
    print("=== PASS: v1.9 RAG pipeline is working ===")


if __name__ == "__main__":
    main()
