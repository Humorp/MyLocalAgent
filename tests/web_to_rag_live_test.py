# ========================================
# MyLocalAgent v2.3
# Optional live Web -> RAG test
# ========================================

from __future__ import annotations

import tempfile
from pathlib import Path

from backend import rag_manager
from backend.knowledge_ingestion import ingest_web_url


def _fake_embed(texts: list[str]) -> list[list[float]]:
    return [
        [float(len(text)), 1.0]
        for text in texts
    ]


def main() -> None:
    print("=== MyLocalAgent v2.3 live Web -> RAG test ===")
    print("Target: https://example.com")

    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        rag_manager.RAG_ROOT = root / "rag"
        rag_manager.RAG_SOURCE_DIR = rag_manager.RAG_ROOT / "sources"
        rag_manager.RAG_DB_PATH = rag_manager.RAG_ROOT / "knowledge_base.db"
        rag_manager.embed_texts = _fake_embed

        result = ingest_web_url("https://example.com")
        if not result.get("success"):
            raise RuntimeError(result)

        assert result.get("source_kind") == "web"
        assert result.get("source_url", "").startswith("https://")
        assert result.get("chunk_count", 0) >= 1

        print("PASS: title =", result.get("web_title"))
        print("PASS: url   =", result.get("source_url"))
        print("PASS: chunks=", result.get("chunk_count"))

    print("=== PASS: live browser -> temporary RAG is working ===")


if __name__ == "__main__":
    main()
