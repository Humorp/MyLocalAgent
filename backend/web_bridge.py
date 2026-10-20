# ========================================
# MyLocalAgent v2.3
# Web Search + Browser Bridge
# ========================================
#
# 目标：
# 1. 把实时网页搜索暴露成 Agent Tool
# 2. 把网页正文读取暴露成 Agent Tool
# 3. 让 Agent Runtime 不直接依赖具体搜索库
# 4. 为 Web -> RAG 知识沉淀提供可复用网页读取入口
#
# 本版 Search Backend：DDGS
# Browser Fetch：requests + BeautifulSoup

from __future__ import annotations

import importlib.util
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

from backend.runtime_config import get_runtime_config


WEB_SEARCH_TOOL = "web_search"
WEB_FETCH_TOOL = "fetch_web_page"


WEB_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": WEB_SEARCH_TOOL,
            "description": (
                "Search the public web for up-to-date information. "
                "Returns result titles, URLs and search snippets. "
                "Use fetch_web_page to read a result in detail before relying on it for substantive claims."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The web search query.",
                    },
                    "max_results": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10,
                        "description": "Maximum number of search results to return.",
                    },
                    "region": {
                        "type": "string",
                        "description": (
                            "Optional DDGS search region, for example wt-wt, us-en or cn-zh."
                        ),
                    },
                    "timelimit": {
                        "type": "string",
                        "enum": ["d", "w", "m", "y"],
                        "description": (
                            "Optional freshness window: d=day, w=week, m=month, y=year."
                        ),
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": WEB_FETCH_TOOL,
            "description": (
                "Fetch and extract readable text from a public HTTP/HTTPS web page. "
                "Use it after web_search when the page content itself is needed. "
                "Private/local network addresses are blocked."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Public HTTP or HTTPS URL to read.",
                    },
                    "max_chars": {
                        "type": "integer",
                        "minimum": 1000,
                        "maximum": 30000,
                        "description": "Maximum extracted text characters returned to the model.",
                    },
                },
                "required": ["url"],
            },
        },
    },
]


class WebToolError(RuntimeError):
    pass


def _config() -> dict:
    return get_runtime_config().get("web", {})


def _dependency_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def get_web_status() -> dict:
    cfg = _config()
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "search_backend": str(cfg.get("search_backend", "ddgs")),
        "ddgs_installed": _dependency_available("ddgs"),
        "bs4_installed": _dependency_available("bs4"),
        "requests_installed": _dependency_available("requests"),
        "region": str(cfg.get("region", "wt-wt")),
        "default_max_results": int(cfg.get("default_max_results", 5)),
        "fetch_timeout_seconds": float(cfg.get("fetch_timeout_seconds", 15)),
        "max_page_chars": int(cfg.get("max_page_chars", 12000)),
        "max_download_bytes": int(cfg.get("max_download_bytes", 2_000_000)),
        "web_to_rag_enabled": bool(
            get_runtime_config().get("knowledge_ingestion", {}).get(
                "web_to_rag_enabled",
                True,
            )
        ),
        "max_ingest_chars": int(
            get_runtime_config().get("knowledge_ingestion", {}).get(
                "max_web_chars",
                60000,
            )
        ),
    }


def get_web_tool_schemas() -> list:
    if not bool(_config().get("enabled", True)):
        return []
    return list(WEB_TOOL_SCHEMAS)


def is_web_tool(tool_name: str) -> bool:
    return tool_name in {
        WEB_SEARCH_TOOL,
        WEB_FETCH_TOOL,
    }


def _clean_search_result(item: dict) -> dict:
    return {
        "title": str(item.get("title") or "").strip(),
        "url": str(item.get("href") or item.get("url") or "").strip(),
        "snippet": str(item.get("body") or item.get("snippet") or "").strip(),
    }


def web_search(
    query: str,
    max_results: int | None = None,
    region: str | None = None,
    timelimit: str | None = None,
) -> dict:
    query = str(query or "").strip()
    if not query:
        return {
            "success": False,
            "error_type": "validation_error",
            "error": "query 不能为空",
        }

    if not _dependency_available("ddgs"):
        return {
            "success": False,
            "error_type": "missing_dependency",
            "error": "未安装 ddgs。请先运行 scripts/install_web_tools.ps1。",
        }

    cfg = _config()
    default_max = int(cfg.get("default_max_results", 5))
    hard_max = int(cfg.get("max_results", 8))
    max_results = int(max_results or default_max)
    max_results = max(1, min(max_results, min(hard_max, 10)))
    region = str(region or cfg.get("region", "wt-wt"))
    safesearch = str(cfg.get("safesearch", "moderate"))
    timeout = float(cfg.get("search_timeout_seconds", 12))

    try:
        from ddgs import DDGS

        raw_results = DDGS(timeout=timeout).text(
            query,
            region=region,
            safesearch=safesearch,
            timelimit=timelimit,
            max_results=max_results,
        )

        results = []
        for item in raw_results or []:
            cleaned = _clean_search_result(item)
            if cleaned["url"]:
                results.append(cleaned)

        return {
            "success": True,
            "query": query,
            "region": region,
            "timelimit": timelimit,
            "count": len(results),
            "results": results,
            "note": (
                "Search snippets are discovery evidence. "
                "Use fetch_web_page on relevant URLs when detailed page content is needed."
            ),
        }

    except Exception as exc:
        return {
            "success": False,
            "error_type": "web_search_error",
            "error": str(exc),
            "query": query,
        }


def _is_forbidden_ip(ip_text: str) -> bool:
    ip = ipaddress.ip_address(ip_text)
    return any(
        (
            ip.is_private,
            ip.is_loopback,
            ip.is_link_local,
            ip.is_multicast,
            ip.is_reserved,
            ip.is_unspecified,
        )
    )


def _validate_url_syntax(url: str) -> tuple[bool, str | None]:
    try:
        parsed = urlsplit(url)
    except Exception:
        return False, "URL 解析失败"

    if parsed.scheme not in ("http", "https"):
        return False, "只允许 http/https URL"

    if not parsed.hostname:
        return False, "URL 缺少 hostname"

    host = parsed.hostname.strip().lower()
    if host in {"localhost", "localhost.localdomain"}:
        return False, "禁止访问 localhost"

    return True, None


def _validate_public_url(url: str) -> tuple[bool, str | None]:
    valid, error = _validate_url_syntax(url)
    if not valid:
        return valid, error

    parsed = urlsplit(url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    try:
        infos = socket.getaddrinfo(
            host,
            port,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        return False, f"域名解析失败：{exc}"

    addresses = {
        info[4][0]
        for info in infos
    }

    for address in addresses:
        try:
            if _is_forbidden_ip(address):
                return False, f"禁止访问本地/私有地址：{address}"
        except ValueError:
            continue

    return True, None


def _extract_readable_html(html: str) -> tuple[str, str]:
    if not _dependency_available("bs4"):
        raise WebToolError(
            "未安装 beautifulsoup4。请先运行 scripts/install_web_tools.ps1。"
        )

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    for tag in soup(
        [
            "script",
            "style",
            "noscript",
            "svg",
            "canvas",
            "form",
            "nav",
            "footer",
        ]
    ):
        tag.decompose()

    root = (
        soup.find("article")
        or soup.find("main")
        or soup.body
        or soup
    )

    lines = []
    last = None
    for raw_line in root.get_text("\n").splitlines():
        line = " ".join(raw_line.split())
        if not line or line == last:
            continue
        lines.append(line)
        last = line

    return title, "\n".join(lines).strip()


def _request_public_url(url: str):
    if not _dependency_available("requests"):
        raise WebToolError("缺少 requests 依赖")

    import requests

    cfg = _config()
    timeout = float(cfg.get("fetch_timeout_seconds", 15))
    max_bytes = int(cfg.get("max_download_bytes", 2_000_000))
    user_agent = str(
        cfg.get(
            "user_agent",
            "MyLocalAgent/2.2 (+local educational web agent)",
        )
    )
    max_redirects = int(cfg.get("max_redirects", 5))

    current_url = url

    for _ in range(max_redirects + 1):
        valid, error = _validate_public_url(current_url)
        if not valid:
            raise WebToolError(error or "URL 被安全策略拒绝")

        response = requests.get(
            current_url,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,text/plain,application/xhtml+xml;q=0.9,*/*;q=0.5",
            },
            timeout=timeout,
            stream=True,
            allow_redirects=False,
        )

        if 300 <= response.status_code < 400:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise WebToolError("重定向响应缺少 Location")
            current_url = urljoin(current_url, location)
            continue

        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()
        allowed = (
            "text/html" in content_type
            or "text/plain" in content_type
            or "application/xhtml+xml" in content_type
            or not content_type
        )
        if not allowed:
            response.close()
            raise WebToolError(
                f"当前 Browser Tool 只读取文本/HTML，Content-Type={content_type}"
            )

        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    response.close()
                    raise WebToolError(
                        f"网页响应过大，超过 {max_bytes} bytes 限制"
                    )
            except ValueError:
                pass

        chunks = []
        total = 0
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                response.close()
                raise WebToolError(
                    f"网页下载超过 {max_bytes} bytes 限制"
                )
            chunks.append(chunk)

        encoding = response.encoding or "utf-8"
        body = b"".join(chunks).decode(
            encoding,
            errors="replace",
        )
        final_url = current_url
        response.close()

        return body, final_url, content_type, total

    raise WebToolError("网页重定向次数过多")


def _read_web_page(
    url: str,
    *,
    max_chars: int,
) -> dict:
    """共享网页正文读取逻辑。

    Tool 读取和 Web->RAG 入库都走同一套 SSRF/重定向/下载大小安全策略。
    """

    url = str(url or "").strip()
    if not url:
        return {
            "success": False,
            "error_type": "validation_error",
            "error": "url 不能为空",
        }

    try:
        body, final_url, content_type, downloaded_bytes = _request_public_url(url)

        if "text/plain" in content_type:
            title = ""
            text = body.strip()
        else:
            title, text = _extract_readable_html(body)

        truncated = len(text) > max_chars
        if truncated:
            text = text[:max_chars]

        return {
            "success": True,
            "requested_url": url,
            "final_url": final_url,
            "title": title,
            "content_type": content_type,
            "downloaded_bytes": downloaded_bytes,
            "text": text,
            "truncated": truncated,
            "returned_chars": len(text),
        }

    except Exception as exc:
        return {
            "success": False,
            "error_type": "web_fetch_error",
            "error": str(exc),
            "url": url,
        }


def fetch_web_page(
    url: str,
    max_chars: int | None = None,
) -> dict:
    """给 LLM Tool 使用的网页阅读接口。

    为控制上下文长度，正文硬上限保持 30k 字符。
    """

    cfg = _config()
    default_max_chars = int(cfg.get("max_page_chars", 12000))
    max_chars = int(max_chars or default_max_chars)
    max_chars = max(1000, min(max_chars, 30000))

    return _read_web_page(
        url,
        max_chars=max_chars,
    )


def fetch_web_document(
    url: str,
    max_chars: int | None = None,
) -> dict:
    """给 Web -> RAG 知识沉淀使用的网页读取接口。

    与 fetch_web_page 不同，它不受 LLM 上下文 30k 的限制，
    但仍受 runtime.json 的 max_web_chars 和下载字节上限约束。
    """

    settings = get_runtime_config().get(
        "knowledge_ingestion",
        {},
    )
    default_max_chars = int(
        settings.get("max_web_chars", 60000)
    )
    hard_max_chars = int(
        settings.get("hard_max_web_chars", 100000)
    )
    max_chars = int(max_chars or default_max_chars)
    max_chars = max(1000, min(max_chars, hard_max_chars))

    return _read_web_page(
        url,
        max_chars=max_chars,
    )


def execute_web_tool(
    tool_name: str,
    arguments: dict,
) -> dict:
    arguments = dict(arguments or {})

    if tool_name == WEB_SEARCH_TOOL:
        return web_search(**arguments)

    if tool_name == WEB_FETCH_TOOL:
        return fetch_web_page(**arguments)

    return {
        "success": False,
        "error_type": "unknown_web_tool",
        "error": f"未知 Web Tool：{tool_name}",
    }
