# ========================================
# MyLocalAgent v2.2
# Web Tool offline smoke test
# ========================================

from backend.web_bridge import (
    WEB_FETCH_TOOL,
    WEB_SEARCH_TOOL,
    WEB_TOOL_SCHEMAS,
    _extract_readable_html,
    _is_forbidden_ip,
    _validate_url_syntax,
    get_web_status,
)


def main():
    print("=== MyLocalAgent v2.2 Web Tool smoke test ===")

    print("\n[1/4] Checking tool schemas...")
    names = {
        item["function"]["name"]
        for item in WEB_TOOL_SCHEMAS
    }
    assert WEB_SEARCH_TOOL in names
    assert WEB_FETCH_TOOL in names
    print("PASS:", sorted(names))

    print("\n[2/4] Checking URL safety rules...")
    assert _validate_url_syntax("https://example.com")[0]
    assert not _validate_url_syntax("file:///C:/Windows/win.ini")[0]
    assert not _validate_url_syntax("http://localhost:8000")[0]
    assert _is_forbidden_ip("127.0.0.1")
    assert _is_forbidden_ip("192.168.1.10")
    assert not _is_forbidden_ip("8.8.8.8")
    print("PASS: local/private URL protection")

    print("\n[3/4] Checking dependencies...")
    status = get_web_status()
    print(status)
    if not status["ddgs_installed"]:
        raise RuntimeError(
            "ddgs is not installed. Run scripts/install_web_tools.ps1 first."
        )
    if not status["bs4_installed"]:
        raise RuntimeError(
            "beautifulsoup4 is not installed. Run scripts/install_web_tools.ps1 first."
        )

    print("\n[4/4] Checking HTML extraction...")
    html = """
    <html>
      <head><title>Web Tool Test</title><style>.x{}</style></head>
      <body>
        <nav>navigation noise</nav>
        <main>
          <h1>Hello Browser</h1>
          <p>MyLocalAgent can extract readable page text.</p>
          <script>ignore_me()</script>
        </main>
      </body>
    </html>
    """
    title, text = _extract_readable_html(html)
    assert title == "Web Tool Test"
    assert "Hello Browser" in text
    assert "extract readable page text" in text
    assert "ignore_me" not in text
    assert "navigation noise" not in text
    print("PASS:", title)

    print("\n=== PASS: v2.2 Web Search / Browser runtime is ready ===")


if __name__ == "__main__":
    main()
