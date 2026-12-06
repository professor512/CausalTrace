"""
CT-2.5.1 — run the full blame-scoring pipeline over every seed case.

For each case: create a run (pipeline + storage) -> replay it (correct every
agent, replay downstream in the sandbox, score blame, store the batch) ->
read the stored blame back -> check it against ground truth:

    injected case  the run must be wrong, and the ground-truth agent must be
                   the primary root cause with the highest blame
    golden case    the run must be correct, verdict not_failed, and every
                   agent's blame 0 (no false positive)
    multi-fault    (--include-multi) verdict joint_cause on exactly the
                   labelled agents

Backends (scripts/phase2_backends.py):
    --api URL   the running API, end to end over HTTP (default http://localhost:8000)
    --db        in-process service layer + Postgres (no HTTP)
    --offline   engine only, no database or API (rehearsal; nothing stored)

Usage (repo root, venv active):
    python scripts/phase2_validation.py
    python scripts/phase2_validation.py --db --include-multi --out docs/results/phase2_validation_reference.md
    python scripts/phase2_validation.py --corrector llm --trials 3 --rpm 14 --db
    python scripts/phase2_validation.py --offline --include-multi

Exit code: 0 if every check passes, 1 if any fails, 2 on a backend/usage error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from phase2_backends import (  # noqa: E402
    ALL_CASES,
    BackendError,
    HttpBackend,
    InMemoryBackend,
    ServiceBackend,
)

from causal_engine.cases import CASES, MULTI_FAULT_CASES  # noqa: E402

ROLES = ("planner", "retriever", "tool_caller", "critic", "executor")
_EPS = 1e-9


def expected_of(case: dict) -> str:
    if case["category"] == "golden":
        return "no blame"
    if "ground_truth_blamed_roles" in case:
        return "joint " + " + ".join(case["ground_truth_blamed_roles"])
    return f"top = {case['ground_truth_blamed_node_role']}"


def evaluate(case: dict, run: dict, detail: dict) -> dict:
    """Check one stored replay against the case's ground truth (pure)."""
    blame = {n["agent_role"]: float(n["blame"]) for n in detail["nodes"]}
    top = max(blame.values(), default=0.0)
    problems = []

    if case["category"] == "golden":
        if run.get("is_correct") is not True:
            problems.append("golden run was not correct")
        if detail["verdict"] != "not_failed":
            problems.append(f"verdict {detail['verdict']} (expected not_failed)")
        if top > _EPS:
            problems.append(f"false positive: blame {top:.2f} on a correct run")
        truth_blame = None
    elif "ground_truth_blamed_roles" in case:
        want = case["ground_truth_blamed_roles"]
        if run.get("is_correct") is not False:
            problems.append("injected run was not wrong")
        if detail["verdict"] != "joint_cause":
            problems.append(f"verdict {detail['verdict']} (expected joint_cause)")
        if detail["root_causes"] != want:
            problems.append(f"root causes {detail['root_causes']} (expected {want})")
        truth_blame = sum(blame.get(r, 0.0) for r in want)
    else:
        want = case["ground_truth_blamed_node_role"]
        if run.get("is_correct") is not False:
            problems.append("injected run was not wrong")
        if detail["primary_root_cause"] != want:
            problems.append(f"primary root cause {detail['primary_root_cause']} (expected {want})")
        if blame.get(want, 0.0) + _EPS < top or top <= _EPS:
            problems.append(f"{want} does not have the highest blame")
        truth_blame = blame.get(want, 0.0)

    cost = detail.get("cost") or {}
    return {
        "case": case["name"],
        "category": "multi_fault" if "ground_truth_blamed_roles" in case else case["category"],
        "expected": expected_of(case),
        "run_id": run["run_id"],
        "replay_batch_id": detail["replay_batch_id"],
        "run_correct": run.get("is_correct"),
        "verdict": detail["verdict"],
        "primary_root_cause": detail["primary_root_cause"],
        "root_causes": detail["root_causes"],
        "blame": blame,
        "truth_blame": truth_blame,
        "n_replays": cost.get("n_replays", 0),
        "n_corrections": cost.get("n_corrections", 0),
        "total_tokens": (cost.get("token_usage") or {}).get("total_tokens", 0),
        "duration_ms": detail.get("duration_ms"),
        "passed": not problems,
        "problems": problems,
    }


def summarize(results: list) -> dict:
    inj = [r for r in results if r["category"] == "injected_failure"]
    gold = [r for r in results if r["category"] == "golden"]
    multi = [r for r in results if r["category"] == "multi_fault"]
    return {
        "cases": len(results),
        "passed": sum(r["passed"] for r in results),
        "top1_correct": sum(r["passed"] for r in inj),
        "injected": len(inj),
        "mean_truth_blame": (sum(r["truth_blame"] for r in inj) / len(inj)) if inj else None,
        "false_positives": sum(any(v > _EPS for v in r["blame"].values()) for r in gold),
        "golden": len(gold),
        "multi_correct": sum(r["passed"] for r in multi),
        "multi": len(multi),
        "replays": sum(r["n_replays"] for r in results),
        "corrections": sum(r["n_corrections"] for r in results),
        "tokens": sum(r["total_tokens"] for r in results),
    }


def render_markdown(results: list, summary: dict, meta: dict) -> str:
    out = [
        "# CausalTrace — Phase 2 validation results (CT-2.5.1)",
        "",
        f"- **When:** {meta['when']}",
        f"- **Backend:** {meta['backend']}",
        f"- **Corrector:** {meta['corrector']}, trials/agent = {meta['trials']}",
        f"- **Wall time:** {meta['seconds']:.1f} s",
        "",
        "| Case | Run correct? | Verdict | " + " | ".join(ROLES) + " | Expected | Result |",
        "|---|---|---|" + "---|" * len(ROLES) + "---|---|",
    ]
    for r in results:
        cells = " | ".join(f"{100 * r['blame'][x]:.0f}%" if x in r["blame"] else "–" for x in ROLES)
        res = "PASS" if r["passed"] else "FAIL: " + "; ".join(r["problems"])
        out.append(f"| {r['case']} | {r['run_correct']} | {r['verdict']} | {cells} | {r['expected']} | {res} |")
    s = summary
    out += [
        "",
        "## Summary",
        "",
        f"- Top-blamed agent = ground truth: **{s['top1_correct']}/{s['injected']}** injected cases",
        f"- Mean blame on the ground-truth agent: **{100 * (s['mean_truth_blame'] or 0):.1f}%**",
        f"- False positives on correct runs: **{s['false_positives']}/{s['golden']}** golden cases",
    ]
    if s["multi"]:
        out.append(f"- Joint attribution correct: **{s['multi_correct']}/{s['multi']}** multi-fault cases")
    out += [
        f"- Cost: {s['replays']} downstream replays, {s['corrections']} corrections, {s['tokens']} LLM tokens",
        f"- **Overall: {'PASS' if s['passed'] == s['cases'] else 'FAIL'}** ({s['passed']}/{s['cases']} checks)",
        "",
    ]
    return "\n".join(out)


def run_sweep(backend, cases, *, corrector="reference", trials=1, log=print) -> list:
    results = []
    for case in cases:
        try:
            run = backend.create_run(case["name"])
            detail = backend.replay(run["run_id"], corrector=corrector, trials=trials)
        except BackendError as exc:
            if exc.status in (401, 503) or exc.status is None:
                raise  # auth / LLM / connectivity: stop, every case would fail the same way
            log(f"  {case['name']:34} ERROR {exc}")
            results.append({"case": case["name"], "category": case["category"], "expected": expected_of(case),
                            "run_id": None, "replay_batch_id": None, "run_correct": None, "verdict": "error",
                            "primary_root_cause": None, "root_causes": [], "blame": {}, "truth_blame": 0.0,
                            "n_replays": 0, "n_corrections": 0, "total_tokens": 0, "duration_ms": None,
                            "passed": False, "problems": [str(exc)]})
            continue
        r = evaluate(case, run, detail)
        log(f"  {r['case']:34} {r['verdict']:12} {'PASS' if r['passed'] else 'FAIL ' + '; '.join(r['problems'])}")
        results.append(r)
    return results


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = p.add_mutually_exclusive_group()
    where.add_argument("--api", metavar="URL", default="http://localhost:8000", help="API base URL (default)")
    where.add_argument("--db", action="store_true", help="in-process service layer + Postgres")
    where.add_argument("--offline", action="store_true", help="engine only, nothing stored")
    p.add_argument("--api-key", help="X-API-Key (default: CAUSALTRACE_API_KEY or first key in API_KEYS)")
    p.add_argument("--corrector", choices=["reference", "llm"], default="reference")
    p.add_argument("--trials", type=int, default=1)
    p.add_argument("--rpm", type=float, default=0, help="LLM requests/minute (--db/--offline; free tier: 14)")
    p.add_argument("--include-multi", action="store_true", help="add the two-fault case (seeds it with --db)")
    p.add_argument("--out", help="write the markdown report here")
    p.add_argument("--json", action="store_true", help="print results as JSON")
    args = p.parse_args(argv)

    cases = list(CASES) + (list(MULTI_FAULT_CASES) if args.include_multi else [])
    assert all(c["name"] in ALL_CASES for c in cases)
    t0 = time.monotonic()

    def go(backend, label):
        print(f"backend: {label}   corrector: {args.corrector}   trials/agent: {args.trials}")
        print(f"health : {backend.health()}\n")
        return run_sweep(backend, cases, corrector=args.corrector, trials=args.trials)

    try:
        if args.offline:
            results = go(InMemoryBackend(rpm=args.rpm), "offline (engine only, nothing stored)")
            label = "offline"
        elif args.db:
            from api.db.session import session_scope

            with session_scope() as session:
                backend = ServiceBackend(session, rpm=args.rpm)
                backend.ensure_seeded(include_multi=args.include_multi)
                results = go(backend, "db (in-process service + Postgres)")
            label = "db"
        else:
            if args.include_multi:
                print("note: --include-multi over HTTP needs the multi-fault case seeded "
                      "(run once with --db --include-multi)\n")
            results = go(HttpBackend(args.api, args.api_key), f"api {args.api}")
            label = f"api {args.api}"
    except BackendError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = summarize(results)
    meta = {"when": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "backend": label,
            "corrector": args.corrector, "trials": args.trials, "seconds": time.monotonic() - t0}
    md = render_markdown(results, summary, meta)
    if args.json:
        print(json.dumps({"meta": meta, "summary": summary, "results": results}, indent=2, default=str))
    else:
        print()
        print(md)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(md)
        print(f"report written to {args.out}")
    return 0 if summary["passed"] == summary["cases"] else 1


if __name__ == "__main__":
    sys.exit(main())
