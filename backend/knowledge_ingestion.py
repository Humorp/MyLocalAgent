# ========================================
# MyLocalAgent v2.3
# Web -> RAG Knowledge Ingestion
# ========================================

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

from backend.rag_manager import ingest_bytes
from backend.runtime_config import get_runtime_config
from backend.web_bridge import fetch_web_document


def _settings() -> dict:
    return get_runtime_config().get(
        "knowledge_ingestion",
        {},
    )


def web_to_rag_enabled() -> bool:
    return bool(
        _settings().get(
            "web_to_rag_enabled",
            True,
        )
    )


def _safe_piece(text: str, max_len: int = 48) -> str:
    text = re.sub(
        r"[^0-9A-Za-z._\-\u4e00-\u9fff]+",
        "_",
        str(text or "").strip(),
    ).strip("_.-")
    return text[:max_len] or "page"


def make_web_source_filename(
    url: str,
    title: str | None = None,
) -> str:
    """为同一 URL 生成稳定文件名。

    稳定文件名的意义：同一个网页以后重新保存时，会被 RAG 层视为
    “同名更新”，而不是不断堆积重复页面。
    """

    parsed = urlsplit(url)
    host = _safe_piece(parsed.hostname or "web", 36)
    digest = hashlib.sha1(
        url.encode("utf-8")
    ).hexdigest()[:10]

    # 标题只用于可读性；URL hash 才负责稳定识别。
    title_piece = _safe_piece(title or "page", 36)

    return (
        f"web__{host}__{digest}__{title_piece}.md"
    )


def build_web_markdown(
    *,
    title: str,
    url: str,
    text: str,
) -> str:
    """把网页正文转换成适合进入 RAG 的确定性 Markdown 文档。"""

    title = str(title or "Untitled Web Page").strip()
    url = str(url or "").strip()
    text = str(text or "").strip()

    return (
        f"# {title}\n\n"
        f"Source URL: {url}\n\n"
        f"Source Type: web\n\n"
        "---\n\n"
        f"{text}\n"
    )


def ingest_web_content(
    *,
    url: str,
    title: str,
    text: str,
    requested_url: str | None = None,
) -> dict:
    """把已经取得的网页正文写入 RAG。

    这个函数本身不联网，适合测试和将来从 Browser/MCP 等不同来源
    统一写入知识库。
    """

    if not web_to_rag_enabled():
        return {
            "success": False,
            "error_type": "feature_disabled",
            "error": "Web -> RAG 已在 runtime.json 中禁用。",
        }

    url = str(url or "").strip()
    title = str(title or "").strip()
    text = str(text or "").strip()

    if not url:
        return {
            "success": False,
            "error_type": "validation_error",
            "error": "url 不能为空",
        }

    if not text:
        return {
            "success": False,
            "error_type": "validation_error",
            "error": "网页正文为空，无法写入 RAG",
        }

    file_name = make_web_source_filename(
        url,
        title,
    )

    markdown = build_web_markdown(
        title=title or url,
        url=url,
        text=text,
    )

    result = ingest_bytes(
        file_name,
        markdown.encode("utf-8"),
        source_kind="web",
        source_url=url,
        source_title=title or url,
        metadata={
            "requested_url": requested_url or url,
            "final_url": url,
        },
    )

    result["web_url"] = url
    result["web_title"] = title or url
    return result


def ingest_web_url(
    url: str,
    *,
    max_chars: int | None = None,
) -> dict:
    """用户确认后：重新安全抓取网页并写入 RAG。"""

    if not web_to_rag_enabled():
        return {
            "success": False,
            "error_type": "feature_disabled",
            "error": "Web -> RAG 已在 runtime.json 中禁用。",
        }

    page = fetch_web_document(
        url,
        max_chars=max_chars,
    )

    if not page.get("success"):
        return page

    result = ingest_web_content(
        url=page["final_url"],
        title=(
            page.get("title")
            or page["final_url"]
        ),
        text=page.get("text", ""),
        requested_url=page.get("requested_url") or url,
    )

    result["web_fetch"] = {
        "requested_url": page.get("requested_url"),
        "final_url": page.get("final_url"),
        "title": page.get("title"),
        "returned_chars": page.get("returned_chars"),
        "truncated": page.get("truncated"),
    }

    return result
