# ========================================
# MyLocalAgent v2.2
# Live Web Search + Browser test
# Requires internet access.
# ========================================

from backend.web_bridge import (
    fetch_web_page,
    web_search,
)


def main():
    print("=== MyLocalAgent v2.2 live web test ===")

    print("\n[1/2] Searching the public web...")
    search = web_search(
        "Model Context Protocol official documentation",
        max_results=3,
    )
    if not search.get("success"):
        raise RuntimeError(search)

    if search.get("count", 0) < 1:
        raise RuntimeError("Web search returned no results")

    for index, item in enumerate(search["results"], start=1):
        print(f"{index}. {item['title']}")
        print(f"   {item['url']}")
        print(f"   {item['snippet'][:160]}")

    print("PASS: web_search")

    print("\n[2/2] Fetching a public HTML page...")
    page = fetch_web_page(
        "https://example.com",
        max_chars=3000,
    )
    if not page.get("success"):
        raise RuntimeError(page)

    if "Example Domain" not in (
        page.get("title", "")
        + "\n"
        + page.get("text", "")
    ):
        raise RuntimeError(
            "Browser fetch succeeded but expected page text was not found"
        )

    print("PASS: fetch_web_page")
    print("title =", page.get("title"))
    print("chars =", page.get("returned_chars"))

    print("\n=== PASS: v2.2 live Web Search + Browser is working ===")


if __name__ == "__main__":
    main()
