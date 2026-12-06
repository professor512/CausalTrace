"""
CT-2.4.1 — replay a stored run and print its blame scores.

Loads the run from Postgres, corrects every agent one at a time, replays
downstream in the side-effect sandbox (CT-2.2), scores blame (CT-2.3), tags
blamed agents with a predicted failure type (CT-3.1.7) unless --no-classify,
and stores the result as a replay batch (CT-2.4.2) unless --no-save.

Needs Postgres (DATABASE_URL in .env; `docker compose up -d postgres`).
The reference corrector needs no API key; --corrector llm needs GEMINI_API_KEY.

Usage (repo root, venv active):
    python scripts/replay_run.py --list
    python scripts/replay_run.py <run_id>
    python scripts/replay_run.py <run_id> --corrector llm --trials 3 --rpm 14
    python scripts/replay_run.py <run_id> --test-case golden-2     # run created without a test case
    python scripts/replay_run.py --new-run injected-stale-retrieval-1   # create a run, then replay it
    python scripts/replay_run.py --show <run_id>                   # stored replays, no re-run
    python scripts/replay_run.py --show <run_id> --batch <replay_batch_id>

Exit codes: 0 ok, 2 bad request (unknown run, no test case, ...),
3 database unreachable, 4 LLM unavailable.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from api.db.models import Run, TestCase  # noqa: E402
from api.db.persistence import RunNotFoundError  # noqa: E402
from api.db.replay_store import (  # noqa: E402
    ReplayBatchNotFoundError,
    list_replay_batches,
    load_replay_batch,
)
from api.db.session import get_database_url, session_scope  # noqa: E402
from api.replay_service import (  # noqa: E402
    MAX_TRIALS,
    ReplayRequestError,
    create_run_from_case,
    replay_run,
)
from api.services import LLMUnavailableError  # noqa: E402
from causal_engine.report_format import format_blame_report  # noqa: E402


def list_runs(session, limit):
    rows = session.execute(
        select(Run, TestCase.name)
        .outerjoin(TestCase, TestCase.test_case_id == Run.test_case_id)
        .order_by(Run.started_at.desc())
        .limit(limit)
    ).all()
    if not rows:
        print("no runs yet: create one with --new-run <case> or POST /runs")
        return
    print(f"{'run_id':36}  {'started (UTC)':19}  {'status':9}  {'correct':7}  test case")
    for run, name in rows:
        correct = {True: "yes", False: "NO", None: "?"}[run.is_correct]
        print(f"{run.run_id}  {run.started_at:%Y-%m-%d %H:%M:%S}  {run.status:9}  {correct:7}  {name or '-'}")


def show(session, run_id, batch_id, as_json):
    if batch_id:
        batch = load_replay_batch(session, run_id, batch_id)
        print(json.dumps(batch, indent=2, default=str) if as_json else format_blame_report(batch))
        return
    items, total = list_replay_batches(session, run_id)
    if as_json:
        print(json.dumps(items, indent=2, default=str))
        return
    if not items:
        print(f"no stored replays for run {run_id}")
        return
    print(f"{total} replay(s) of run {run_id}, newest first:")
    for b in items:
        root = " + ".join(b["root_causes"]) or "-"
        print(f"  {b['replay_batch_id']}  {b['started_at']:%Y-%m-%d %H:%M:%S}  {b['corrector']:9}  "
              f"x{b['trials_per_node']}  {b['verdict']:12}  {root}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_id", nargs="?", help="run to replay")
    p.add_argument("--corrector", choices=["reference", "llm"], default="reference")
    p.add_argument("--trials", type=int, default=1, help=f"trials per agent (1-{MAX_TRIALS}; LLM: 3)")
    p.add_argument("--rpm", type=float, default=0, help="LLM requests/minute cap (free tier: 14)")
    p.add_argument("--test-case", help="correctness definition for a run created without one")
    p.add_argument("--no-joint", action="store_true", help="disable the multi-fault joint fallback")
    p.add_argument("--no-save", action="store_true", help="print only; do not store the replay batch")
    p.add_argument("--no-classify", action="store_true", help="skip CT-3.1.7 failure-type tagging")
    p.add_argument("--json", action="store_true", help="print JSON instead of the table")
    p.add_argument("--new-run", metavar="CASE", help="run this seed test case, store it, then replay it")
    p.add_argument("--list", action="store_true", help="list recent runs")
    p.add_argument("--limit", type=int, default=20, help="rows for --list")
    p.add_argument("--show", metavar="RUN_ID", help="print stored replays of a run (no re-run)")
    p.add_argument("--batch", help="with --show: one stored replay batch")
    args = p.parse_args()

    if not (args.list or args.show or args.new_run or args.run_id):
        p.print_usage(sys.stderr)
        print("error: give a run_id, --new-run CASE, --list or --show RUN_ID", file=sys.stderr)
        return 2

    try:
        with session_scope() as session:
            if args.list:
                list_runs(session, args.limit)
                return 0
            if args.show:
                show(session, args.show, args.batch, args.json)
                return 0

            run_id = args.run_id
            if args.new_run:
                run_id = create_run_from_case(session, args.new_run)
                session.flush()
                print(f"created run {run_id} from test case {args.new_run!r}\n")

            outcome = replay_run(
                session, run_id,
                corrector=args.corrector, trials=args.trials, test_case_name=args.test_case,
                joint_fallback=not args.no_joint, rpm=args.rpm, save=not args.no_save,
                created_by="cli", classify=not args.no_classify,
            )
            report = outcome.report.to_dict()
            report["test_case_name"] = outcome.test_case_name
            report["replay_batch_id"] = outcome.replay_batch_id
            if args.json:
                print(json.dumps(report, indent=2, default=str))
            else:
                print(format_blame_report(report))
                if outcome.classification_error:
                    print(f"\nFailure classification skipped: {outcome.classification_error}")
                if outcome.replay_batch_id:
                    print(f"\nStored as replay batch {outcome.replay_batch_id}  "
                          f"(GET /runs/{run_id}/replays/{outcome.replay_batch_id})")
                else:
                    print("\nNot stored (--no-save).")
    except (RunNotFoundError, ReplayBatchNotFoundError, ReplayRequestError, ValueError) as exc:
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
