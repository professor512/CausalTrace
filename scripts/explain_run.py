"""
CT-3.2.5 — explain a stored run's root cause in plain language.

Builds the fact sheet from a stored replay batch (the run's newest unless
--batch), generates a grounded explanation (every sentence cites the facts
it uses, checked by the guardrails), prints it with its citations and stores
it in `explanations` unless --no-save.

Needs Postgres for stored runs (`docker compose up -d postgres`). The
template generator needs no API key; the default `--generator llm` needs
GEMINI_API_KEY. `--case` works fully offline (no database).

Usage (repo root, venv active):
    python scripts/explain_run.py <run_id>                       # newest replay batch, LLM
    python scripts/explain_run.py <run_id> --generator template
    python scripts/explain_run.py <run_id> --batch <replay_batch_id>
    python scripts/explain_run.py --show <run_id>                # stored explanations
    python scripts/explain_run.py --case injected-stale-retrieval-1 --generator template   # offline

Exit codes: 0 ok, 2 bad request (unknown run, never replayed, ...),
3 database unreachable, 4 LLM unavailable.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from explain.format import format_explanation  # noqa: E402
from explain.generator import GENERATORS  # noqa: E402


def offline(case_name: str, generator: str) -> dict:
    """Run a seed case in memory, reference-blame it, tag it, explain it."""
    from causal_engine.blame import score_trace
    from causal_engine.cases import CASES, MULTI_FAULT_CASES, run_case
    from causal_engine.intervention import ReferenceCorrector
    from classifier.tagging import tag_report
    from explain.generator import explain_report

    cases = {c["name"]: c for c in CASES + MULTI_FAULT_CASES}
    if case_name not in cases:
        raise ValueError(f"unknown case {case_name!r}; one of {sorted(cases)}")
    case = cases[case_name]
    trace, _, _ = run_case(case)
    report = score_trace(trace, ReferenceCorrector(), case)
    tag_report(report, trace)
    client = None
    if generator == "llm":
        from api.services import get_llm_client

        client = get_llm_client()
    return explain_report(report.to_dict(), generator=generator, llm_client=client).to_dict()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_id", nargs="?", help="run to explain")
    p.add_argument("--batch", help="replay batch to explain (default: the run's newest)")
    p.add_argument("--generator", choices=GENERATORS, default="llm")
    p.add_argument("--no-save", action="store_true", help="print only; do not store")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--show", metavar="RUN_ID", help="print a run's stored explanations")
    p.add_argument("--case", help="offline: explain a seed test case without Postgres")
    args = p.parse_args()

    if args.case:
        from api.services import LLMUnavailableError

        try:
            exp = offline(args.case, args.generator)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        except LLMUnavailableError as exc:
            print(f"error: LLM unavailable: {exc}", file=sys.stderr)
            return 4
        print(json.dumps(exp, indent=2, default=str) if args.json else format_explanation(exp))
        return 0

    if not (args.run_id or args.show):
        p.print_usage(sys.stderr)
        print("error: give a run_id, --show RUN_ID or --case NAME", file=sys.stderr)
        return 2

    from sqlalchemy.exc import OperationalError

    from api.db.explanation_store import list_explanations
    from api.db.persistence import RunNotFoundError
    from api.db.replay_store import ReplayBatchNotFoundError
    from api.db.session import get_database_url, session_scope
    from api.explain_service import ExplainRequestError, NoReplayError, explain_run
    from api.services import LLMUnavailableError

    try:
        with session_scope() as session:
            if args.show:
                items, total = list_explanations(session, args.show)
                if args.json:
                    print(json.dumps(items, indent=2, default=str))
                elif not items:
                    print(f"no stored explanations for run {args.show}")
                for e in ([] if args.json else items):
                    print(f"--- {e['explanation_id']}  {e['generated_at']:%Y-%m-%d %H:%M:%S}  "
                          f"batch {e['replay_batch_id']}")
                    print(format_explanation(e, show_facts=False), "\n")
                return 0
            outcome = explain_run(session, args.run_id, replay_batch_id=args.batch, generator=args.generator,
                                  created_by="cli", save=not args.no_save)
            exp = outcome.explanation.to_dict()
            if args.json:
                print(json.dumps({**exp, "explanation_id": outcome.explanation_id,
                                  "replay_batch_id": outcome.replay_batch_id}, indent=2, default=str))
            else:
                print(f"Run {args.run_id}, replay batch {outcome.replay_batch_id}\n")
                print(format_explanation(exp))
                print(f"\nStored as explanation {outcome.explanation_id}" if outcome.explanation_id
                      else "\nNot stored (--no-save).")
    except (RunNotFoundError, ReplayBatchNotFoundError, NoReplayError, ExplainRequestError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except LLMUnavailableError as exc:
        print(f"error: LLM unavailable: {exc}", file=sys.stderr)
        return 4
    except OperationalError as exc:
        reason = str(exc.orig).strip().splitlines()[0] if exc.orig else "connection failed"
        print(f"error: cannot reach Postgres at {get_database_url()}: {reason}\n"
              "start it with: docker compose up -d postgres", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
