"""
CT-1.5.3 — Phase 1 milestone demo (no replay yet).

Shows, end to end: run the pipeline -> inject a failure -> detect that the
outcome is wrong -> store the trace in Postgres -> reload it as a DAG ->
prove the stored trace still shows exactly which node was corrupted.

Usage (repo root, venv active, Postgres up + schema applied, DATABASE_URL set):
    python scripts/milestone_demo.py
    python scripts/milestone_demo.py --keep    # don't delete the demo runs afterwards
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from sqlalchemy import delete

from api.db.models import Run
from api.db.persistence import load_dag, load_trace_dict, save_trace
from api.db.session import session_scope
from causal_engine.cases import CASES_BY_NAME, run_case
from instrumentation.dag import build_dag, render_dag_text

KEEP = "--keep" in sys.argv
BASE, INJECTED = "golden-3", "injected-stale-retrieval-1"   # same query, one corrupted node


def banner(text: str) -> None:
    print(f"\n{'=' * 72}\n{text}\n{'=' * 72}")


def run_and_store(session, name: str) -> str:
    case = CASES_BY_NAME[name]
    trace, run, ok = run_case(case)
    run_id = save_trace(
        session, trace, is_correct=ok, created_by="milestone_demo",
        injected_failure_type=case["failure_type"],
    )
    print(f"case            : {name}")
    print(f"query           : {case['query']}")
    print(f"injection       : {case['pipeline_kwargs'] or 'none'}")
    print(f"final response  : {run.final_output['response_text']}")
    print(f"correct?        : {ok}   (check: {case['correctness_check_type']})")
    print(f"stored run_id   : {run_id}  ({len(trace.calls)} nodes, {len(trace.edges)} edges)")
    return run_id


def main() -> int:
    ids = []
    with session_scope() as session:
        banner("1. GOLDEN RUN — pipeline behaves correctly")
        good = run_and_store(session, BASE)
        banner("2. SAME QUERY, FAILURE INJECTED into the retriever")
        bad = run_and_store(session, INJECTED)
        ids = [good, bad]

    with session_scope() as session:
        banner("3. RELOAD BOTH TRACES FROM POSTGRES AS DAGs")
        for label, rid in (("golden", good), ("injected", bad)):
            print(f"\n[{label}]")
            print(render_dag_text(load_dag(session, rid)))

        banner("4. DIFF THE TWO STORED TRACES — which node differs?")
        g, b = load_trace_dict(session, good), load_trace_dict(session, bad)
        for gn, bn in zip(g["nodes"], b["nodes"]):
            same = gn["input"] == bn["input"] and gn["output"] == bn["output"]
            print(f"  [{gn['sequence_index']}] {gn['agent_role']:<12} {'identical' if same else 'DIFFERS'}")
            if not same:
                for k in sorted(set(gn["input"]) | set(bn["input"])):
                    if gn["input"].get(k) != bn["input"].get(k):
                        print(f"        input.{k}: {gn['input'].get(k)!r} -> {bn['input'].get(k)!r}")
                for k in sorted(set(gn["output"]) | set(bn["output"])):
                    if gn["output"].get(k) != bn["output"].get(k) and k not in ("policy_text", "matched_keywords", "match_score"):
                        print(f"        output.{k}: {gn['output'].get(k)!r} -> {bn['output'].get(k)!r}")

        banner("5. ROUND-TRIP CHECK")
        orig = build_dag(run_case(CASES_BY_NAME[INJECTED])[0])
        stored = load_dag(session, bad)
        print(f"same role chain after reload: "
              f"{[orig.nodes[n]['agent_role'] for n in orig] == [stored.nodes[n]['agent_role'] for n in stored]}")

        if not KEEP:
            session.execute(delete(Run).where(Run.run_id.in_(ids)))
            session.commit()
            print("\n(demo runs deleted; use --keep to retain them)")

    banner("Phase 1 milestone: run -> inject -> detect -> store -> reload — OK")
    print("Next (Phase 2): counterfactual replay would now substitute a corrected output\n"
          "at each node and show that fixing the RETRIEVER restores the correct answer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
