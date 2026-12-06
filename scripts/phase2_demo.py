"""
CT-2.5.3 — Phase 2 milestone demo: trigger a replay through the API and show
blame scores per agent for a failed run.

    1. the API is up
    2. create a run from an injected-failure test case -> the answer is wrong
    3. POST /runs/{id}/replay -> blame per agent, root cause named
    4. the evidence: the root-cause agent's corrected output, and the final
       answer it produces (wrong -> right)
    5. GET /runs/{id}/replays -> the result is stored, linked to the run

Usage (repo root, venv active; API running: docker compose up -d):
    python scripts/phase2_demo.py
    python scripts/phase2_demo.py --case injected-hallucinated-tool-arg-1 --pause
    python scripts/phase2_demo.py --corrector llm          # needs GEMINI_API_KEY in the API container
    python scripts/phase2_demo.py --offline                # rehearse without Docker (nothing stored)

Exit code: 0 if the demo's root cause matches the case's ground truth, 1 if
not, 2 on a backend error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from phase2_backends import ALL_CASES, BackendError, HttpBackend, InMemoryBackend  # noqa: E402

from causal_engine.report_format import format_blame_report  # noqa: E402

DEFAULT_CASE = "injected-stale-retrieval-1"


def banner(text: str) -> None:
    print(f"\n{'=' * 72}\n{text}\n{'=' * 72}")


def answer_of(output: dict) -> str:
    if not output:
        return "<none>"
    if output.get("response_text"):
        return output["response_text"]
    return json.dumps(output, sort_keys=True)


def expected_text(case: dict) -> str:
    spec = case["correctness_check_spec"]
    kind = case["correctness_check_type"]
    if kind == "exact_match":
        return repr(spec["expected_value"])
    if kind == "contains_keyword":
        return "an answer containing " + ", ".join(repr(k) for k in spec["keywords"])
    if kind == "schema_valid":
        return f"a valid '{spec.get('field')}' object ({', '.join(spec.get('required', []))})"
    return kind


def truth_of(case: dict) -> list:
    return case.get("ground_truth_blamed_roles") or [case["ground_truth_blamed_node_role"]]


def run_demo(backend, case_name: str, *, corrector: str = "reference", trials: int = 1,
             pause=lambda: None) -> bool:
    case = ALL_CASES[case_name]

    banner("1. The API is up")
    print(f"health      : {backend.health()}")
    pause()

    banner(f"2. A failing run  (test case {case_name})")
    run = backend.create_run(case_name)
    print(f"query       : {case['query']}")
    print(f"injected    : {case['failure_type']}  (we know the culprit: {' + '.join(truth_of(case))};"
          " the engine is not told)")
    print(f"answer      : {answer_of(run['final_output'])!r}")
    print(f"expected    : {expected_text(case)}")
    print(f"correct?    : {run['is_correct']}")
    print(f"run_id      : {run['run_id']}")
    pause()

    banner(f"3. POST /runs/{{id}}/replay   (corrector={corrector}, trials/agent={trials})")
    detail = backend.replay(run["run_id"], corrector=corrector, trials=trials)
    print(format_blame_report(detail))
    pause()

    banner("4. The evidence behind the verdict")
    roots = detail["root_causes"]
    if not roots:
        print("No agent was blamed: nothing to show.")
    for role in roots:
        node = next(n for n in detail["nodes"] if n["agent_role"] == role)
        print(f"{role}: corrected output -> {json.dumps(node['corrected_output'], sort_keys=True)[:300]}")
        print(f"  final answer with only {role} corrected: {answer_of(node['replayed_final_output'])!r}")
        print(f"  correct after this one change?           : {node['outcome_after_intervention']}")
    if detail.get("joint"):
        j = detail["joint"]
        print(f"joint repair: corrected {j['repaired']} together -> fixed={j['fixed']}; "
              f"each one necessary: {j['necessary']}")
    print("every replay ran in the CT-2.2 side-effect sandbox (live tools blocked); "
          f"writes suppressed: {detail.get('suppressed_side_effects', 0)}")
    pause()

    if getattr(backend, "name", "") == "offline":
        banner("5. Replays of this run   (offline: kept in memory, nothing stored)")
    else:
        banner("5. Stored in Postgres, linked to the run   (GET /runs/{id}/replays)")
    stored = backend.list_replays(run["run_id"])
    for b in stored["items"]:
        print(f"  batch {b['replay_batch_id']}  verdict={b['verdict']}  root causes={b['root_causes']}  "
              f"by={b['created_by']}")
    print(f"  {stored['total']} replay(s) for run {run['run_id']}")

    ok = sorted(roots) == sorted(truth_of(case))
    banner("Result: " + ("root cause matches the injected fault" if ok
                         else f"MISMATCH: blamed {roots}, injected {truth_of(case)}"))
    return ok


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--api", default="http://localhost:8000", help="API base URL")
    p.add_argument("--api-key", help="X-API-Key (default: CAUSALTRACE_API_KEY or first key in API_KEYS)")
    p.add_argument("--offline", action="store_true", help="no API/DB: engine only (rehearsal)")
    p.add_argument("--case", default=DEFAULT_CASE,
                   choices=sorted(n for n, c in ALL_CASES.items() if c["category"] == "injected_failure"))
    p.add_argument("--corrector", choices=["reference", "llm"], default="reference")
    p.add_argument("--trials", type=int, default=1)
    p.add_argument("--pause", action="store_true", help="wait for Enter between steps (live demo)")
    args = p.parse_args(argv)

    backend = InMemoryBackend() if args.offline else HttpBackend(args.api, args.api_key)
    pause = (lambda: input("\n[Enter] ")) if args.pause else (lambda: None)
    try:
        ok = run_demo(backend, args.case, corrector=args.corrector, trials=args.trials, pause=pause)
    except BackendError as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        if args.case == "injected-multi-fault-1" and exc.status == 422 and not args.offline:
            print("the multi-fault case is not seeded by default: run "
                  "`python scripts/phase2_validation.py --db --include-multi` once", file=sys.stderr)
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
