"""
CT-2.1.5 — manual end-to-end test of single-node counterfactual replay.

Runs one seed case (a known-bad trace for the injected cases), substitutes a
corrected output for ONE node, re-executes everything downstream, and reports
whether the final answer flips from wrong to correct.

No Postgres needed. The reference and manual correctors need no API key;
the LLM corrector needs GEMINI_API_KEY in .env.

Usage (repo root, venv active):
    python scripts/replay_single_node.py --case injected-stale-retrieval-1 --node retriever
    python scripts/replay_single_node.py --case injected-stale-retrieval-1 --node critic
    python scripts/replay_single_node.py --case injected-hallucinated-tool-arg-1 --node tool_caller --corrector llm
    python scripts/replay_single_node.py --case injected-stale-retrieval-1 --node retriever \\
        --corrector manual --output '{"policy_id": "electronics_14_day", ...}'
    python scripts/replay_single_node.py --case injected-schema-mismatch-1 --node tool_caller --json
    python scripts/replay_single_node.py --list

Exit code: 0 on success (whatever the verdict), 2 on a usage/correction error.
Use --expect fixed|still_wrong|still_correct|broke to make it assert.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from causal_engine.cases import CASES, CASES_BY_NAME, run_case  # noqa: E402
from causal_engine.intervention import (  # noqa: E402
    CorrectionError,
    ManualCorrector,
    NodeNotFoundError,
    ReferenceCorrector,
)
from causal_engine.replay import run_intervention  # noqa: E402


def banner(text: str) -> None:
    print(f"\n{'=' * 72}\n{text}\n{'=' * 72}")


def make_corrector(args):
    if args.corrector == "reference":
        return ReferenceCorrector()
    if args.corrector == "manual":
        if not args.output:
            sys.exit("--corrector manual needs --output '<json>' (or @path/to/file.json)")
        raw = args.output
        if raw.startswith("@"):
            with open(raw[1:]) as fh:
                raw = fh.read()
        return ManualCorrector(json.loads(raw), notes="supplied on the command line")
    from causal_engine.llm_corrector import LLMCorrector
    from api.config.llm_client import client  # raises if GEMINI_API_KEY is unset

    return LLMCorrector(client)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--case", default="injected-stale-retrieval-1")
    p.add_argument("--node", default="retriever", help="agent_role or node_id to intervene on")
    p.add_argument("--corrector", choices=["reference", "llm", "manual"], default="reference")
    p.add_argument("--output", help="manual corrected output: JSON string or @file.json")
    p.add_argument("--expect", choices=["fixed", "still_wrong", "still_correct", "broke"])
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    p.add_argument("--list", action="store_true", help="list seed cases and exit")
    args = p.parse_args()

    if args.list:
        for c in CASES:
            print(f"{c['name']:36} {c['category']:17} blamed={c['ground_truth_blamed_node_role']}")
        return 0
    if args.case not in CASES_BY_NAME:
        print(f"unknown case {args.case!r}; use --list", file=sys.stderr)
        return 2

    case = CASES_BY_NAME[args.case]
    trace, _, original_ok = run_case(case)
    try:
        result = run_intervention(trace, args.node, make_corrector(args), case)
    except (CorrectionError, NodeNotFoundError) as exc:
        print(f"replay failed: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result.to_dict(), indent=2, default=str))
    else:
        iv, oc = result.intervention, result.outcome
        banner(f"1. Original run  ({case['name']})")
        print(f"query          : {case['query']}")
        print(f"injected fault : {case['failure_type']}  (ground truth: {case['ground_truth_blamed_node_role']})")
        print(f"nodes          : {' -> '.join(n.agent_role for n in trace.calls)}")
        print(f"final output   : {trace.step('executor').output['response_text']!r}")
        print(f"correct?       : {original_ok}   [{oc.check_type}]")

        banner(f"2. Intervention on {iv.agent_role}  (strategy={iv.strategy}, model={iv.model_used})")
        print(f"changed        : {iv.changed}   fields: {iv.changed_fields}")
        for k in iv.changed_fields:
            print(f"  {k:18}: {iv.original_output.get(k)!r}\n  {'':18}  -> {iv.corrected_output.get(k)!r}")
        if iv.notes:
            print(f"notes          : {iv.notes}")

        banner("3. Downstream re-execution")
        r = result.replay
        print(f"reused         : {r.reused_roles}")
        print(f"replaced       : [{iv.agent_role!r}]")
        print(f"re-executed    : {r.reexecuted_roles}")
        print(f"skipped        : {r.skipped_roles}")
        print(f"final output   : {r.final_output['response_text']!r}")

        banner("4. Outcome")
        print(f"correct before : {oc.original_correct}")
        print(f"correct after  : {oc.replayed_correct}")
        print(f"verdict        : {oc.status.upper()}  (delta {oc.delta:+d})")

    if args.expect and result.outcome.status != args.expect:
        print(f"\nEXPECTATION FAILED: wanted {args.expect}, got {result.outcome.status}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
