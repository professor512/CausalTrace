"""
CT-1.7.2 — apply the schema (both files) and seed the 9 test cases.

    python scripts/seed_test_cases.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from api.db.init_db import init_db  # noqa: E402


def main() -> int:
    n = init_db()
    print(f"schema applied; {n} test cases seeded/updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())