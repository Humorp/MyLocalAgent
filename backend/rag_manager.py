# ========================================
# MyLocalAgent v2.3
# Local RAG Knowledge Base + Web Source Metadata
# ========================================

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from backend.runtime_config import (
    PROJECT_ROOT,
    get_runtime_config,
)
from backend.model_providers import (
    get_embedding_provider,
)

RAG_ROOT = PROJECT_ROOT / "data" / "rag"
RAG_SOURCE_DIR = RAG_ROOT / "sources"
RAG_DB_PATH = RAG_ROOT / "knowledge_base.db"

_RUNTIME_CONFIG = get_runtime_config()
_RAG_SETTINGS = _RUNTIME_CONFIG["rag"]

EMBEDDING_MODEL = str(
    _RUNTIME_CONFIG["model"]["embedding_model"]
)

DEFAULT_CHUNK_SIZE = int(
    _RAG_SETTINGS["chunk_size"]
)
DEFAULT_CHUNK_OVERLAP = int(
    _RAG_SETTINGS["chunk_overlap"]
)
DEFAULT_TOP_K = int(
    _RAG_SETTINGS["default_top_k"]
)
MAX_TOP_K = int(
    _RAG_SETTINGS["max_top_k"]
)

SUPPORTED_SUFFIXES = {
    ".txt",
    ".md",
    ".csv",
    ".pdf",
}


def _connect() -> sqlite3.Connection:
    RAG_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )
    RAG_SOURCE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    connection = sqlite3.connect(
        RAG_DB_PATH,
        timeout=30,
    )
    connection.row_factory = sqlite3.Row
    connection.execute(
        "PRAGMA foreign_keys = ON"
    )
    return connection


@contextmanager
def _db_connection():
    """SQLite transaction context that always closes the connection.

    sqlite3.Connection's built-in context manager commits/rolls back,
    but does not close the database handle on exit. On Windows that can
    keep temporary databases locked and make TemporaryDirectory cleanup
    fail with WinError 32.
    """

    connection = _connect()

    try:
        # Keep sqlite's normal transaction semantics:
        # commit on success, rollback on exception.
        with connection:
            yield connection
    finally:
        # Explicitly release the Windows file handle.
        connection.close()


def _ensure_source_metadata_columns(connection: sqlite3.Connection) -> None:
    """向旧版 v1.9/v2.x RAG 数据库追加 Web 来源元数据列。

    SQLite 的 ALTER TABLE ADD COLUMN 对已有数据安全：
    旧文档会自动视为 source_kind=file。
    """

    columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(rag_sources)"
        ).fetchall()
    }

    migrations = [
        (
            "source_kind",
            "ALTER TABLE rag_sources "
            "ADD COLUMN source_kind TEXT NOT NULL DEFAULT 'file'",
        ),
        (
            "source_url",
            "ALTER TABLE rag_sources "
            "ADD COLUMN source_url TEXT",
        ),
        (
            "source_title",
            "ALTER TABLE rag_sources "
            "ADD COLUMN source_title TEXT",
        ),
        (
            "metadata_json",
            "ALTER TABLE rag_sources "
            "ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'",
        ),
    ]

    for column_name, statement in migrations:
        if column_name not in columns:
            connection.execute(statement)


def init_rag_db() -> None:
    with _db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rag_sources (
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

        _ensure_source_metadata_columns(connection)

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rag_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                FOREIGN KEY(source_id)
                    REFERENCES rag_sources(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_rag_chunks_source
            ON rag_chunks(source_id)
            """
        )

        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_rag_chunks_model
            ON rag_chunks(embedding_model)
            """
        )


def _safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(
        r"[^0-9A-Za-z._\-\u4e00-\u9fff]+",
        "_",
        name,
    )
    return name or "document.txt"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode_text_bytes(data: bytes) -> str:
    encodings = (
        "utf-8-sig",
        "utf-8",
        "gb18030",
        "latin-1",
    )

    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue

    return data.decode(
        "utf-8",
        errors="replace",
    )


def _extract_pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "当前环境还没有安装 pypdf。"
            "请先执行：pip install pypdf"
        ) from exc

    reader = PdfReader(str(path))
    pages = []

    for index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if text.strip():
            pages.append(
                f"\n\n--- PDF Page {index + 1} ---\n\n{text.strip()}"
            )

    return "".join(pages).strip()


def extract_text_from_path(path: Path) -> str:
    suffix = path.suffix.lower()

    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(
            f"RAG 暂不支持文件类型：{suffix or '无扩展名'}"
        )

    if suffix == ".pdf":
        text = _extract_pdf_text(path)
    else:
        text = _decode_text_bytes(
            path.read_bytes()
        )

    text = text.replace(
        "\r\n",
        "\n",
    ).replace(
        "\r",
        "\n",
    )

    text = re.sub(
        r"\n{3,}",
        "\n\n",
        text,
    ).strip()

    if not text:
        raise ValueError(
            "文件中没有提取到可用于 RAG 的文本。"
        )

    return text


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """按字符数切块，并保留一小段重叠上下文。"""

    if chunk_size <= 0:
        raise ValueError(
            "chunk_size 必须大于 0"
        )

    overlap = max(
        0,
        min(
            overlap,
            chunk_size - 1,
        ),
    )

    paragraphs = [
        part.strip()
        for part in re.split(
            r"\n\s*\n",
            text,
        )
        if part.strip()
    ]

    base_chunks = []
    buffer = ""

    for paragraph in paragraphs:
        candidate = (
            f"{buffer}\n\n{paragraph}"
            if buffer
            else paragraph
        )

        if len(candidate) <= chunk_size:
            buffer = candidate
            continue

        if buffer:
            base_chunks.append(
                buffer
            )
            buffer = ""

        # 单个段落超长时，直接滑窗切分。
        if len(paragraph) > chunk_size:
            start = 0
            step = max(
                1,
                chunk_size - overlap,
            )

            while start < len(paragraph):
                piece = paragraph[
                    start:
                    start + chunk_size
                ].strip()

                if piece:
                    base_chunks.append(
                        piece
                    )

                start += step
        else:
            buffer = paragraph

    if buffer:
        base_chunks.append(
            buffer
        )

    # 如果原文没有空行，仍然保证可以切块。
    if not base_chunks and text:
        step = max(
            1,
            chunk_size - overlap,
        )
        base_chunks = [
            text[start:start + chunk_size].strip()
            for start in range(
                0,
                len(text),
                step,
            )
            if text[start:start + chunk_size].strip()
        ]

    # 对按段落生成的 chunk 额外加入字符级 overlap。
    if overlap > 0 and len(base_chunks) > 1:
        chunks = []

        for index, chunk in enumerate(base_chunks):
            if index == 0:
                chunks.append(chunk)
                continue

            prefix = base_chunks[
                index - 1
            ][-overlap:]

            merged = (
                f"{prefix}\n\n{chunk}"
                if prefix
                else chunk
            )

            chunks.append(
                merged[:chunk_size + overlap]
            )

        return chunks

    return base_chunks


def _chunks(sequence: list[str], size: int) -> Iterable[list[str]]:
    for start in range(
        0,
        len(sequence),
        size,
    ):
        yield sequence[
            start:start + size
        ]


def embed_texts(
    texts: list[str],
) -> list[list[float]]:
    if not texts:
        return []

    provider = get_embedding_provider()
    all_embeddings = []

    # 仍然分批，避免一次把大量 Chunk 交给底层 Provider。
    for batch in _chunks(
        texts,
        32,
    ):
        embeddings = provider.embed(
            batch,
            model=EMBEDDING_MODEL,
        )

        if len(embeddings) != len(batch):
            raise RuntimeError(
                "Embedding 数量与输入文本数量不一致。"
            )

        all_embeddings.extend(
            embeddings
        )

    return all_embeddings


def check_embedding_backend() -> dict:
    try:
        vectors = embed_texts(
            ["MyLocalAgent RAG health check"]
        )

        dimension = (
            len(vectors[0])
            if vectors
            else 0
        )

        return {
            "ok": True,
            "model": EMBEDDING_MODEL,
            "dimension": dimension,
            "provider": get_embedding_provider().provider_name,
            "provider_info": get_embedding_provider().describe(),
        }

    except Exception as exc:
        return {
            "ok": False,
            "model": EMBEDDING_MODEL,
            "dimension": 0,
            "provider": get_embedding_provider().provider_name,
            "provider_info": get_embedding_provider().describe(),
            "error": str(exc),
        }


def _delete_source_row(
    connection: sqlite3.Connection,
    source_id: int,
) -> None:
    row = connection.execute(
        "SELECT stored_path FROM rag_sources WHERE id = ?",
        (source_id,),
    ).fetchone()

    connection.execute(
        "DELETE FROM rag_sources WHERE id = ?",
        (source_id,),
    )

    if row:
        stored_path = Path(
            row["stored_path"]
        )
        if stored_path.exists():
            try:
                stored_path.unlink()
            except OSError:
                pass


def ingest_bytes(
    file_name: str,
    data: bytes,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
    source_kind: str = "file",
    source_url: str | None = None,
    source_title: str | None = None,
    metadata: dict | None = None,
) -> dict:
    init_rag_db()

    source_kind = str(source_kind or "file").strip().lower()
    if source_kind not in {"file", "web"}:
        source_kind = "file"

    source_url = (
        str(source_url).strip()
        if source_url
        else None
    )
    source_title = (
        str(source_title).strip()
        if source_title
        else None
    )
    metadata = dict(metadata or {})
    metadata_json = json.dumps(
        metadata,
        ensure_ascii=False,
        sort_keys=True,
    )

    suffix = Path(file_name).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(
            "知识库目前支持 TXT / MD / CSV / PDF。"
        )

    sha256 = _sha256_bytes(
        data
    )
    safe_name = _safe_filename(
        file_name
    )

    with _db_connection() as connection:
        existing = connection.execute(
            "SELECT * FROM rag_sources WHERE sha256 = ?",
            (sha256,),
        ).fetchone()

        if existing:
            return {
                "success": True,
                "already_exists": True,
                "source_id": existing["id"],
                "file_name": existing["file_name"],
                "chunk_count": existing["chunk_count"],
                "embedding_model": existing["embedding_model"],
                "source_kind": existing["source_kind"],
                "source_url": existing["source_url"],
                "source_title": existing["source_title"],
            }

        # 同名文件视为更新，避免知识库里长期堆叠旧版本。
        same_name = connection.execute(
            "SELECT id FROM rag_sources WHERE file_name = ?",
            (safe_name,),
        ).fetchone()

        if same_name:
            _delete_source_row(
                connection,
                same_name["id"],
            )

        stored_path = (
            RAG_SOURCE_DIR
            / f"{sha256[:12]}__{safe_name}"
        )
        stored_path.write_bytes(data)

        text = extract_text_from_path(
            stored_path
        )
        chunks = chunk_text(
            text,
            chunk_size=chunk_size,
            overlap=overlap,
        )

        if not chunks:
            raise ValueError(
                "文本切块后没有得到有效内容。"
            )

        embeddings = embed_texts(
            chunks
        )

        now = datetime.now(
            timezone.utc
        ).isoformat()

        cursor = connection.execute(
            """
            INSERT INTO rag_sources (
                file_name,
                stored_path,
                file_type,
                file_size,
                sha256,
                embedding_model,
                chunk_count,
                created_at,
                source_kind,
                source_url,
                source_title,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                safe_name,
                str(stored_path),
                suffix,
                len(data),
                sha256,
                EMBEDDING_MODEL,
                len(chunks),
                now,
                source_kind,
                source_url,
                source_title,
                metadata_json,
            ),
        )

        source_id = cursor.lastrowid

        connection.executemany(
            """
            INSERT INTO rag_chunks (
                source_id,
                chunk_index,
                content,
                embedding_json,
                embedding_model
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    source_id,
                    index,
                    chunk,
                    json.dumps(
                        embedding,
                        ensure_ascii=False,
                    ),
                    EMBEDDING_MODEL,
                )
                for index, (
                    chunk,
                    embedding,
                ) in enumerate(
                    zip(
                        chunks,
                        embeddings,
                    )
                )
            ],
        )

    return {
        "success": True,
        "already_exists": False,
        "source_id": source_id,
        "file_name": safe_name,
        "chunk_count": len(chunks),
        "embedding_model": EMBEDDING_MODEL,
        "characters": len(text),
        "source_kind": source_kind,
        "source_url": source_url,
        "source_title": source_title,
    }


def ingest_uploaded_file(
    uploaded_file,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> dict:
    data = uploaded_file.getvalue()
    return ingest_bytes(
        uploaded_file.name,
        data,
        chunk_size=chunk_size,
        overlap=overlap,
    )


def ingest_file(
    path: str | Path,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> dict:
    path = Path(path)
    return ingest_bytes(
        path.name,
        path.read_bytes(),
        chunk_size=chunk_size,
        overlap=overlap,
    )


def _cosine_similarity(
    vector_a: list[float],
    vector_b: list[float],
) -> float:
    if not vector_a or not vector_b:
        return 0.0

    if len(vector_a) != len(vector_b):
        return 0.0

    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0

    for value_a, value_b in zip(
        vector_a,
        vector_b,
    ):
        dot += value_a * value_b
        norm_a += value_a * value_a
        norm_b += value_b * value_b

    if norm_a <= 0 or norm_b <= 0:
        return 0.0

    return dot / math.sqrt(
        norm_a * norm_b
    )


def search_knowledge_base(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    min_score: float = 0.0,
) -> dict:
    init_rag_db()

    query = str(query or "").strip()
    if not query:
        return {
            "success": False,
            "error_type": "validation_error",
            "error": "query 不能为空",
        }

    top_k = max(
        1,
        min(
            int(top_k),
            MAX_TOP_K,
        ),
    )

    with _db_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                c.id,
                c.chunk_index,
                c.content,
                c.embedding_json,
                s.id AS source_id,
                s.file_name,
                s.embedding_model,
                s.source_kind,
                s.source_url,
                s.source_title
            FROM rag_chunks AS c
            JOIN rag_sources AS s
                ON s.id = c.source_id
            WHERE c.embedding_model = ?
            """,
            (EMBEDDING_MODEL,),
        ).fetchall()

    if not rows:
        return {
            "success": False,
            "error_type": "empty_knowledge_base",
            "error": (
                "知识库还没有使用当前 Embedding 模型建立索引。"
                "请先在侧栏加入 TXT / MD / CSV / PDF 文件。"
            ),
            "embedding_model": EMBEDDING_MODEL,
        }

    query_embedding = embed_texts(
        [query]
    )[0]

    scored = []

    for row in rows:
        embedding = json.loads(
            row["embedding_json"]
        )
        score = _cosine_similarity(
            query_embedding,
            embedding,
        )

        if score < min_score:
            continue

        scored.append(
            {
                "source_id": row["source_id"],
                "source": row["file_name"],
                "source_kind": row["source_kind"],
                "source_url": row["source_url"],
                "source_title": row["source_title"],
                "chunk_index": row["chunk_index"],
                "score": round(
                    score,
                    4,
                ),
                "content": row["content"],
            }
        )

    scored.sort(
        key=lambda item: item["score"],
        reverse=True,
    )

    matches = scored[:top_k]

    return {
        "success": True,
        "query": query,
        "embedding_model": EMBEDDING_MODEL,
        "top_k": top_k,
        "matches": matches,
        "candidate_chunks": len(rows),
    }


def list_sources() -> list[dict]:
    init_rag_db()

    with _db_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                id,
                file_name,
                file_type,
                file_size,
                sha256,
                embedding_model,
                chunk_count,
                created_at,
                source_kind,
                source_url,
                source_title,
                metadata_json
            FROM rag_sources
            ORDER BY id DESC
            """
        ).fetchall()

    return [
        dict(row)
        for row in rows
    ]


def delete_source(
    source_id: int,
) -> bool:
    init_rag_db()

    with _db_connection() as connection:
        before = connection.execute(
            "SELECT COUNT(*) FROM rag_sources WHERE id = ?",
            (int(source_id),),
        ).fetchone()[0]

        if before:
            _delete_source_row(
                connection,
                int(source_id),
            )

        return bool(before)


def clear_knowledge_base() -> None:
    init_rag_db()

    with _db_connection() as connection:
        connection.execute(
            "DELETE FROM rag_sources"
        )

    if RAG_SOURCE_DIR.exists():
        for path in RAG_SOURCE_DIR.iterdir():
            if path.is_file():
                try:
                    path.unlink()
                except OSError:
                    pass
            elif path.is_dir():
                shutil.rmtree(
                    path,
                    ignore_errors=True,
                )


def get_rag_status() -> dict:
    init_rag_db()

    with _db_connection() as connection:
        source_count = connection.execute(
            "SELECT COUNT(*) FROM rag_sources"
        ).fetchone()[0]

        chunk_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM rag_chunks
            WHERE embedding_model = ?
            """,
            (EMBEDDING_MODEL,),
        ).fetchone()[0]

    return {
        "embedding_model": EMBEDDING_MODEL,
        "embedding_provider": get_embedding_provider().provider_name,
        "embedding_provider_info": get_embedding_provider().describe(),
        "database_path": str(RAG_DB_PATH),
        "source_directory": str(RAG_SOURCE_DIR),
        "source_count": source_count,
        "chunk_count": chunk_count,
        "supported_types": sorted(
            SUPPORTED_SUFFIXES
        ),
        "chunk_size": DEFAULT_CHUNK_SIZE,
        "chunk_overlap": DEFAULT_CHUNK_OVERLAP,
    }
