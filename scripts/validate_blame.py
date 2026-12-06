"""
CT-2.3.4 — validate blame scores against hand-labelled ground truth.

Scores every node of every seed case (and the CT-2.3.5 multi-fault case) and
checks:
  * injected cases: the ground-truth node has the highest blame (rank 1,
    the primary root cause)
  * golden cases:   no blame at all (verdict not_failed)
  * multi-fault:    the blamed set equals the labelled set

No Postgres needed. The reference corrector needs no API key; the LLM
corrector needs GEMINI_API_KEY in .env (use --trials > 1 for graded scores).

Usage (repo root, venv active):
    python scripts/validate_blame.py
    python scripts/validate_blame.py --corrector llm --trials 3
    python scripts/validate_blame.py --case injected-stale-retrieval-1 --verbose
    python scripts/validate_blame.py --json

Exit code: 0 if every check passes, 1 if any fails, 2 on a usage error.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from causal_engine.blame import JOINT_CAUSE, NOT_FAILED, score_trace  # noqa: E402
from causal_engine.cases import CASES, MULTI_FAULT_CASES, run_case  # noqa: E402
from causal_engine.intervention import ReferenceCorrector  # noqa: E402

ROLES = ("planner", "retriever", "tool_caller", "critic", "executor")


def make_corrector(name, rpm=0):
    if name == "reference":
        return ReferenceCorrector()
    from api.config.llm_client import client  # raises if GEMINI_API_KEY is unset
    from causal_engine.llm_corrector import LLMCorrector

    return LLMCorrector(client, min_interval_s=60.0 / rpm if rpm else 0.0)


def check(case, report):
    """-> (passed, expectation text)"""
    if case["category"] == "golden":
        return report.verdict == NOT_FAILED and not report.root_causes, "no blame"
    if "ground_truth_blamed_roles" in case:
        want = case["ground_truth_blamed_roles"]
        return report.verdict == JOINT_CAUSE and report.root_causes == want, f"joint {want}"
    want = case["ground_truth_blamed_node_role"]
    return report.primary_root_cause == want, f"top = {want}"


def print_evidence(report):
    """Per-node trial evidence, including why corrections failed."""
    for n in report.nodes:
        print(f"    {n.agent_role:12} blame={n.blame:.3f} sufficiency={n.sufficiency:.2f} "
              f"fixes={n.fixes}/{n.valid_trials} changed={n.changed} failed_trials={len(n.errors)}")
        for err in dict.fromkeys(n.errors):  # unique, in order
            print(f"        error: {err[:300]}")
        if n.changed and n.corrected_output is not None and n.agent_role in ("critic", "executor"):
            shown = {k: n.corrected_output.get(k) for k in ("decision", "response_text") if k in n.corrected_output}
            print(f"        corrected: {shown}")
    if report.joint:
        for step in report.joint.steps:
            extra = f"  {step['error'][:200]}" if "error" in step else ""
            print(f"    joint: {step['role']:12} {step['action']}{extra}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--corrector", choices=["reference", "llm"], default="reference")
    p.add_argument("--trials", type=int, default=1, help="trials per node (LLM: try 3-5)")
    p.add_argument("--rpm", type=float, default=0,
                   help="LLM: max requests per minute (free tier: use 14). Rate-limit errors are waited out regardless")
    p.add_argument("--case", help="validate one case by name")
    p.add_argument("--no-multi", action="store_true", help="skip the multi-fault case")
    p.add_argument("--injected-only", action="store_true",
                   help="skip golden cases (saves LLM calls; golden runs can't receive blame)")
    p.add_argument("--verbose", action="store_true",
                   help="print per-node evidence for every case (failing cases always get it)")
    p.add_argument("--json", action="store_true", help="print every report as JSON")
    args = p.parse_args()

    cases = list(CASES) + ([] if args.no_multi else list(MULTI_FAULT_CASES))
    if args.injected_only:
        cases = [c for c in cases if c["category"] != "golden"]
    if args.case:
        cases = [c for c in cases if c["name"] == args.case]
        if not cases:
            print(f"unknown case {args.case!r}", file=sys.stderr)
            return 2

    corrector = make_corrector(args.corrector, args.rpm)
    rows, reports = [], []
    for case in cases:
        trace, _, _ = run_case(case)
        report = score_trace(trace, corrector, case, trials=args.trials)
        passed, want = check(case, report)
        rows.append((case, report, passed, want))
        reports.append(report.to_dict())

    if args.json:
        print(json.dumps(reports, indent=2, default=str))
    else:
        print(f"corrector={args.corrector}  trials/node={args.trials}\n")
        head = f"{'case':34} {'verdict':12} " + " ".join(f"{r[:8]:>8}" for r in ROLES) + f"  {'expected':30} result"
        print(head)
        print("-" * len(head))
        for case, report, passed, want in rows:
            pct = report.percentages()
            cells = " ".join(f"{pct[r]:>7.1f}%" if r in pct else f"{'-':>8}" for r in ROLES)
            print(f"{case['name']:34} {report.verdict:12} {cells}  {want:30} {'PASS' if passed else 'FAIL'}")
            if args.verbose or not passed:
                print_evidence(report)

    injected = [r for r in rows if r[0]["category"] == "injected_failure" and "ground_truth_blamed_roles" not in r[0]]
    golden = [r for r in rows if r[0]["category"] == "golden"]
    multi = [r for r in rows if "ground_truth_blamed_roles" in r[0]]
    ok = all(r[2] for r in rows)
    if not args.json:
        print()
        print(f"top-blamed == ground truth : {sum(r[2] for r in injected)}/{len(injected)} injected cases")
        print(f"no blame on correct runs   : {sum(r[2] for r in golden)}/{len(golden)} golden cases")
        if multi:
            print(f"joint attribution correct  : {sum(r[2] for r in multi)}/{len(multi)} multi-fault cases")
        waits = getattr(corrector, "rate_limit_waits", 0)
        if waits:
            print(f"rate-limit waits           : {waits} (provider 429s waited out)")
        print(f"\n{'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
