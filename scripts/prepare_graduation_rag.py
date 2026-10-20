from __future__ import annotations

import sys
from pathlib import Path

# When this file is executed as:
#   python scripts/prepare_graduation_rag.py
# Python puts the scripts/ directory on sys.path, not the project root.
# Add the project root explicitly so `import backend...` works reliably.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.rag_manager import ingest_file


FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "graduation_rag.txt"


def main() -> None:
    result = ingest_file(FIXTURE)
    print("=== Graduation RAG fixture ===")
    print(result)
    if not result.get("success"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
