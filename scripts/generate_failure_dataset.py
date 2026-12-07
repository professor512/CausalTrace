"""
CT-3.1.2 — generate the failure classifier's labelled training dataset.

Runs every synthetic scenario (classifier/scenarios.py: 4 intents x every
fixture order x several phrasings x one fault per run, all 5 roles), scores
blame with the reference corrector, and writes:

    data/failure_classifier/dataset_v2.csv       classifier rows (blamed + labelled)
    data/failure_classifier/dataset_v2_card.md   counts per class / hook / drop reason

No Postgres, no API key, ~10 s. Deterministic.

Usage (repo root, venv active):
    python scripts/generate_failure_dataset.py            # (re)write both files
    python scripts/generate_failure_dataset.py --check    # fail if they are stale
    python scripts/generate_failure_dataset.py --all-nodes --out /tmp/all_nodes.csv

Exit code: 0 ok, 1 if --check finds a difference.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from classifier.dataset import (  # noqa: E402
    DEFAULT_DATASET_PATH,
    build_dataset,
    classification_rows,
    dataset_card,
    rows_to_csv,
)

DEFAULT_CARD_PATH = DEFAULT_DATASET_PATH.with_name(DEFAULT_DATASET_PATH.stem + "_card.md")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_DATASET_PATH, help="dataset CSV path")
    ap.add_argument("--card", type=Path, default=DEFAULT_CARD_PATH, help="dataset card path")
    ap.add_argument("--all-nodes", action="store_true", help="write every node, not only classifier rows")
    ap.add_argument("--check", action="store_true", help="compare with the files on disk, write nothing")
    args = ap.parse_args(argv)

    ds = build_dataset()
    rows = ds.rows() if args.all_nodes else classification_rows(ds.rows())
    csv_text, card_text = rows_to_csv(rows), dataset_card(ds)

    if args.check:
        stale = [p for p, text in ((args.out, csv_text), (args.card, card_text))
                 if not p.exists() or p.read_text(encoding="utf-8") != text]
        for p in stale:
            print(f"STALE: {p} (run scripts/generate_failure_dataset.py)")
        if not stale:
            print(f"OK: {args.out.name} and {args.card.name} match a fresh generation ({len(rows)} rows)")
        return 1 if stale else 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(csv_text, encoding="utf-8")
    args.card.write_text(card_text, encoding="utf-8")
    counts = ds.drop_counts()
    print(f"wrote {args.out} ({len(rows)} rows from {len(ds.runs)} failed runs)")
    print(f"wrote {args.card}")
    print("dropped: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
