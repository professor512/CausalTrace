"""
CT-4.3.3 — blind human evaluation of explanations (also completes CT-3.2.4).

    python scripts/explanation_human_eval.py                 # kit with template explanations (no LLM)
    python scripts/explanation_human_eval.py --llm --rpm 8   # kit with template AND LLM explanations
    python scripts/explanation_human_eval.py --llm --rpm 12 --model gemini-3.5-flash-lite   # free-tier friendly
    python scripts/explanation_human_eval.py --summarize data/eval/human_eval/scores_*.csv

The kit goes to data/eval/human_eval/: sheet.md (what reviewers read: facts +
explanation under a blind id), scores_blank.csv (copy to
scores_<name>.csv and fill in), key.json (blind id -> run and generator; don't
open before scoring). --summarize joins the scores with the key and writes
docs/results/explanation_human_eval_v1.md. Exit codes: 0 ok, 2 bad input, 3 daily quota used up,
4 LLM unavailable.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agents"))

from evaluation.dataset import load_eval_items  # noqa: E402
from evaluation.human_eval import (  # noqa: E402
    HUMAN_EVAL_DIR,
    build_kit,
    llm_explainer,
    read_scores,
    render_summary,
    summarize,
    template_explainer,
    write_kit,
)

SUMMARY_MD = ROOT / "docs" / "results" / "explanation_human_eval_v1.md"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Blind human evaluation of explanations (CT-4.3.3).")
    ap.add_argument("--llm", action="store_true", help="also generate LLM explanations (needs GEMINI_API_KEY)")
    ap.add_argument("--rpm", type=float, default=0.0, help="--llm: at most this many Gemini calls per minute")
    ap.add_argument("--model", default=None,
                    help="--llm: Gemini model for the explanations (default: the product's EXPLANATION_MODEL)")
    ap.add_argument("--summarize", nargs="+", metavar="CSV", help="score files to summarize")
    args = ap.parse_args(argv)

    if args.summarize:
        key_path = HUMAN_EVAL_DIR / "key.json"
        if not key_path.exists():
            print(f"{key_path} not found: build the kit first", file=sys.stderr)
            return 2
        paths = [Path(p) for pattern in args.summarize for p in (glob.glob(pattern) or [pattern])]
        rows = read_scores(paths)
        if not rows:
            print("no complete score rows found (every criterion needs a 1-5 score)", file=sys.stderr)
            return 2
        text = render_summary(summarize(rows, json.loads(key_path.read_text(encoding="utf-8"))))
        SUMMARY_MD.write_text(text, encoding="utf-8", newline="\n")
        print(text)
        print(f"wrote {SUMMARY_MD.relative_to(ROOT)}")
        return 0

    explainers = {"template": template_explainer()}
    if args.llm:
        try:
            from api.config.llm_client import client
        except Exception as exc:  # noqa: BLE001
            print(f"LLM unavailable: {exc}", file=sys.stderr)
            return 4
        from evaluation.llm_subset import PacedClient

        explainers["llm"] = llm_explainer(PacedClient(client, args.rpm), model=args.model)
    from evaluation.llm_subset import StopRun

    try:
        kit = build_kit(load_eval_items(), explainers)
    except StopRun as exc:
        print(f"stopped: {exc}\nNothing was written; fix the cause (quota reset / key) and run it again.",
              file=sys.stderr)
        return 3
    paths = write_kit(kit)
    fallbacks = sum(e["fallback"] for e in kit["entries"] if e["generator"] == "llm")
    models = sorted({str(e["model_used"]) for e in kit["entries"] if e["generator"] == "llm"})
    print(f"{len(kit['entries'])} blind entries ({', '.join(explainers)})"
          + (f"; LLM model: {', '.join(models)}" if models else "")
          + (f"; LLM fell back to the template on {fallbacks}" if args.llm else ""))
    print("wrote " + ", ".join(str(p.relative_to(ROOT)) for p in paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
