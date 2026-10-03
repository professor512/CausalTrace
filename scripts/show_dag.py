"""
CT-1.2.7 — visually sanity-check DAGs built from real pipeline runs.

Usage (from repo root):
    python scripts/show_dag.py            # text output only
    python scripts/show_dag.py --draw     # also saves PNGs to data/generated/
                                          # (needs: pip install matplotlib)
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from pipeline import run_pipeline
from instrumentation.instrument import Trace, active_trace
from instrumentation.dag import build_dag, render_dag_text, draw_dag

QUERIES = [
    ("golden-1", "Where's my order #1042?", {}),
    ("golden-2", "Can I return order #1042, a blender bought 10 days ago?", {}),
    ("golden-4", "What's your return policy on gift cards?", {}),
    ("injected-stale-retrieval-1",
     "Can I return order #1055, headphones bought 20 days ago?",
     {"force_policy_id": "standard_30_day"}),
]


def main() -> None:
    draw = "--draw" in sys.argv
    if draw:
        os.makedirs("data/generated", exist_ok=True)

    for case_id, query, kwargs in QUERIES:
        trace = Trace()
        with active_trace(trace):
            run_pipeline(query, **kwargs)
        dag = build_dag(trace)
        print(f"\n=== {case_id}: {query}")
        print(render_dag_text(dag))
        if draw:
            print("  saved:", draw_dag(dag, f"data/generated/dag_{case_id}.png"))


if __name__ == "__main__":
    main()
