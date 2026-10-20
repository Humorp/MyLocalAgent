from __future__ import annotations

import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    print("=== MyLocalAgent Finalization smoke test ===")

    print("[1/4] Checking graduation benchmark definition...")
    data = json.loads((ROOT / "config" / "eval_cases.json").read_text(encoding="utf-8"))
    suites = data["suites"]
    cases = {item["id"] for item in data["cases"]}
    assert "graduation_core" in suites
    assert "graduation_all" in suites
    assert len(suites["graduation_all"]["case_ids"]) >= 12
    assert set(suites["graduation_all"]["case_ids"]).issubset(cases)
    print("PASS")

    print("[2/4] Parsing framework comparison Python files...")
    for path in sorted((ROOT / "framework_comparison").glob("*.py")):
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    print("PASS")

    print("[3/4] Checking GitHub release files...")
    required = [
        "README.md",
        ".gitignore",
        ".env.example",
        "LICENSE",
        "requirements-core.txt",
        "requirements-frameworks.txt",
        "docs/ARCHITECTURE.md",
        "docs/LEARNING_MAP.md",
        "docs/FRAMEWORK_COMPARISON.md",
        "docs/BENCHMARK_GUIDE.md",
    ]
    for rel in required:
        assert (ROOT / rel).exists(), rel
    print("PASS")

    print("[4/4] Checking benchmark fixture uniqueness...")
    fixture = (ROOT / "tests" / "fixtures" / "graduation_rag.txt").read_text(encoding="utf-8")
    assert "AURORA-ZEPHYR-42" in fixture
    assert "17 sensor nodes" in fixture
    assert "45 days" in fixture
    print("PASS")

    print("=== PASS: project finalization package is ready ===")


if __name__ == "__main__":
    main()
