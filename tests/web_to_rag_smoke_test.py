# ========================================
# MyLocalAgent v2.3
# Web -> RAG offline smoke test
# ========================================

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

from backend import rag_manager
from backend.knowledge_ingestion import (
    build_web_markdown,
    ingest_web_content,
    make_web_source_filename,
)


def _fake_embed(texts: list[str]) -> list[list[float]]:
    keywords = (
        "mcp",
        "dbscan",
        "agent",
        "ollama",
        "browser",
    )

    vectors = []
    for text in texts:
        lowered = text.lower()
        vectors.append(
            [float(lowered.count(word)) for word in keywords]
            + [1.0]
        )
    return vectors


def main() -> None:
    print("=== MyLocalAgent v2.3 Web -> RAG smoke test ===")

    print("\n[1/5] Checking deterministic web filename + Markdown...")
    url = "https://example.com/agent-notes"
    name_a = make_web_source_filename(url, "Agent Notes")
    name_b = make_web_source_filename(url, "Agent Notes")
    assert name_a == name_b
    assert name_a.endswith(".md")

    markdown = build_web_markdown(
        title="Agent Notes",
        url=url,
        text="MCP connects standardized tools and data sources.",
    )
    assert "Source URL: https://example.com/agent-notes" in markdown
    assert "MCP connects" in markdown
    print("PASS")

    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)

        # 把 RAG 数据库完全切到临时目录，不污染正式知识库。
        rag_manager.RAG_ROOT = root / "rag"
        rag_manager.RAG_SOURCE_DIR = rag_manager.RAG_ROOT / "sources"
        rag_manager.RAG_DB_PATH = rag_manager.RAG_ROOT / "knowledge_base.db"
        rag_manager.embed_texts = _fake_embed

        print("\n[2/5] Checking legacy SQLite migration...")
        rag_manager.RAG_ROOT.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(rag_manager.RAG_DB_PATH)
        con.execute(
            """
            CREATE TABLE rag_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                sha256 TEXT NOT NULL UNIQUE,
                embedding_model TEXT NOT NULL,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        con.commit()
        con.close()

        rag_manager.init_rag_db()
        con = sqlite3.connect(rag_manager.RAG_DB_PATH)
        columns = {
            row[1]
            for row in con.execute("PRAGMA table_info(rag_sources)").fetchall()
        }
        con.close()
        assert {"source_kind", "source_url", "source_title", "metadata_json"} <= columns
        print("PASS")

        print("\n[3/5] Saving a web page into temporary RAG...")
        first = ingest_web_content(
            url=url,
            title="Agent Notes",
            text=(
                "Model Context Protocol (MCP) connects standardized external tools "
                "and data sources to an AI agent. Browser tools can fetch web pages."
            ),
        )
        assert first["success"] is True
        assert first["source_kind"] == "web"
        assert first["source_url"] == url
        assert first["chunk_count"] >= 1
        print("PASS")

        print("\n[4/5] Checking duplicate protection + source metadata...")
        duplicate = ingest_web_content(
            url=url,
            title="Agent Notes",
            text=(
                "Model Context Protocol (MCP) connects standardized external tools "
                "and data sources to an AI agent. Browser tools can fetch web pages."
            ),
        )
        assert duplicate["already_exists"] is True

        sources = rag_manager.list_sources()
        assert len(sources) == 1
        assert sources[0]["source_kind"] == "web"
        assert sources[0]["source_url"] == url
        assert sources[0]["source_title"] == "Agent Notes"
        print("PASS")

        print("\n[5/5] Retrieving the saved web knowledge...")
        result = rag_manager.search_knowledge_base(
            "What does MCP connect?",
            top_k=3,
        )
        assert result["success"] is True
        assert result["matches"]
        top = result["matches"][0]
        assert top["source_kind"] == "web"
        assert top["source_url"] == url
        assert "MCP" in top["content"]
        print(
            "PASS: top source =",
            top["source_title"],
            top["source_url"],
        )

    print("\n=== PASS: v2.3 Web -> RAG knowledge loop is ready ===")


if __name__ == "__main__":
    main()
