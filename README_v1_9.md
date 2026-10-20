# MyLocalAgent v1.9 — Local RAG

v1.9 adds a persistent local Retrieval-Augmented Generation pipeline to the existing v1.8 Agent + MCP runtime.

## Architecture

```text
Document
  ↓
Text extraction
  ↓
Chunking (1200 chars, 200 overlap)
  ↓
Ollama /api/embed
  ↓
qwen3-embedding:0.6b
  ↓
SQLite-backed vector store
  ↓
search_knowledge_base Tool
  ↓
Qwen Agent
  ↓
Final answer grounded in retrieved chunks
```

The first version deliberately uses a small self-built SQLite vector store instead of Chroma/FAISS so the retrieval logic remains visible and easy to study.

## New files

- `backend/rag_manager.py` — extraction, chunking, embedding, persistence and cosine retrieval.
- `backend/rag_bridge.py` — exposes RAG retrieval as an Agent Tool.
- `tests/rag_smoke_test.py` — end-to-end RAG test using a temporary vector database.
- `scripts/check_rag_prereqs.ps1` — checks Ollama, embedding model and optional PDF support.

## Modified files

- `backend/local_agent.py` — merges Native + RAG + MCP Tool schemas and dispatches RAG calls.
- `frontend/app.py` — adds a RAG Knowledge Base sidebar and RAG trace labels.

## 1. Pull the embedding model

```powershell
ollama pull qwen3-embedding:0.6b
```

The model is only used for embeddings. Your existing Qwen chat model continues to generate the final answers.

## 2. Optional PDF support

TXT, Markdown and CSV require no new parser. For PDF:

```powershell
uv pip install --python "F:\AI\environments\streamlit\Scripts\python.exe" "pypdf>=5,<7"
```

## 3. Smoke test

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.rag_smoke_test
```

The test checks:

1. Ollama embedding endpoint.
2. Text chunking.
3. Temporary document indexing.
4. Semantic vector retrieval.

It does not modify the real knowledge-base database.

## 4. Start Streamlit

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

Open `📚 RAG 知识库` in the sidebar.

1. Click `检测 Embedding 模型`.
2. Upload a TXT / MD / CSV / PDF.
3. Click `建立 / 更新 RAG 索引`.
4. Select `自研 Agent`.
5. Ask a question such as:

```text
请只根据我的 RAG 知识库回答：这份文档如何解释 MCP 的作用？必须调用知识库检索工具，并说明信息来自哪个文件。
```

The expected trace contains:

```text
📚 RAG · 准备调用 search_knowledge_base
RAG工具 search_knowledge_base 开始执行
RAG工具 search_knowledge_base 完成
```

## Storage

The persistent index is stored under:

```text
data/rag/knowledge_base.db
data/rag/sources/
```

A source with the same content hash is not indexed twice. Uploading a changed file with the same filename replaces the older indexed version.

## Why SQLite instead of a vector database?

This version is intended for learning. Embeddings are stored as JSON vectors in SQLite and cosine similarity is computed directly in Python. This makes the full RAG path visible:

```text
query → embedding → compare vectors → sort → top-k chunks
```

For thousands or millions of chunks, a dedicated vector index such as FAISS, Qdrant, Milvus or pgvector would be more appropriate. That optimization is intentionally postponed.
