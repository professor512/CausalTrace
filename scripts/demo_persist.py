"""
CT-1.3.6 — save / load / list runs in Postgres from the command line, to
prove data survives a container restart (named volume) and is lost only
when the volume is deleted (`docker-compose down -v`).

Usage (from repo root, venv active, Postgres up, schema applied,
DATABASE_URL set in your local .env — see api/db/session.py):

    python scripts/demo_persist.py save [--query "..."]
    python scripts/demo_persist.py list
    python scripts/demo_persist.py load <run_id>
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from sqlalchemy import select

from api.db.models import Run
from api.db.persistence import RunNotFoundError, load_dag, save_trace
from api.db.session import session_scope
from instrumentation.dag import render_dag_text
from instrumentation.instrument import Trace, active_trace
from pipeline import run_pipeline

DEFAULT_QUERY = "Can I return order #1042, a blender bought 10 days ago?"


def cmd_save(args: argparse.Namespace) -> int:
    trace = Trace()
    with active_trace(trace):
        run = run_pipeline(args.query)
    with session_scope() as session:
        run_id = save_trace(session, trace, created_by="demo_persist")
    print(f"saved run {run_id} ({len(trace.calls)} nodes, {len(trace.edges)} edges)")
    print(f"final response: {run.final_output['response_text']}")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    with session_scope() as session:
        rows = session.scalars(select(Run).order_by(Run.started_at.desc()).limit(10)).all()
        if not rows:
            print("no runs stored")
        for r in rows:
            print(f"{r.run_id}  {r.status:<10} {r.started_at.isoformat()}")
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    with session_scope() as session:
        try:
            dag = load_dag(session, args.run_id)
        except RunNotFoundError as exc:
            print(f"NOT FOUND: {exc}")
            return 1
        print(render_dag_text(dag))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_save = sub.add_parser("save", help="run the pipeline and store the trace")
    p_save.add_argument("--query", default=DEFAULT_QUERY)
    p_save.set_defaults(func=cmd_save)

    p_list = sub.add_parser("list", help="show the 10 most recent runs")
    p_list.set_defaults(func=cmd_list)

    p_load = sub.add_parser("load", help="reload a stored run and print its DAG")
    p_load.add_argument("run_id")
    p_load.set_defaults(func=cmd_load)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
