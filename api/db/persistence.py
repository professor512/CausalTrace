"""
Trace persistence — CausalTrace (CT-1.3.3 save, CT-1.3.4 load)

    save_trace(session, trace, ...)  -> run_id
        Writes one `runs` row, its `nodes`, and its `edges` for a completed
        Trace (or the dict from `Trace.to_dict()`). Validates the DAG first
        (cycle / dangling edge) so nothing is written for a malformed trace.
        It only FLUSHES; the caller owns commit/rollback (use
        `api.db.session.session_scope()` to commit).

    load_trace_dict(session, run_id) -> dict
        Rebuilds the exact `Trace.to_dict()` shape from stored rows.
        `parent_node_id` is not stored (Edge is the source of truth) so it
        is derived from edges here.

    load_dag(session, run_id) -> networkx.DiGraph
        `build_dag(load_trace_dict(...))` — the DAG the causal engine will
        replay against.

Run-level fields not present on a Trace (status, is_correct,
injected_failure_type, created_by, ...) are passed in by the caller.
Defaults when omitted: started_at/completed_at/duration_ms are derived from
the nodes, and final_output is the executor node's output (the last node),
per CausalTrace_Data_Model.md §4.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional, Union

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db.models import Edge, Node, Run
from instrumentation.dag import build_dag
from instrumentation.instrument import Trace


class RunNotFoundError(LookupError):
    """No run with this run_id exists."""


class RunAlreadyExistsError(ValueError):
    """A run with this run_id has already been saved."""


def _to_datetime(value: Union[str, datetime]) -> datetime:
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def save_trace(
    session: Session,
    trace: Union[Trace, dict],
    *,
    status: str = "completed",
    is_correct: Optional[bool] = None,
    final_output: Optional[dict] = None,
    injected_failure_type: Optional[str] = None,
    test_case_id: Optional[str] = None,
    created_by: str = "unknown",
) -> str:
    data: dict = trace if isinstance(trace, dict) else trace.to_dict()

    # Validate structure BEFORE touching the DB (raises ValueError on a
    # cycle or an edge pointing at an unknown node).
    build_dag(data)

    run_id = data["run_id"]
    if session.get(Run, run_id) is not None:
        raise RunAlreadyExistsError(f"run {run_id} already exists")

    nodes = sorted(data["nodes"], key=lambda n: n["sequence_index"])

    if nodes:
        started_at = min(_to_datetime(n["started_at"]) for n in nodes)
        completed_at: Optional[datetime] = max(_to_datetime(n["completed_at"]) for n in nodes)
        duration_ms: Optional[int] = int((completed_at - started_at).total_seconds() * 1000)
    else:
        started_at = datetime.now(timezone.utc)
        completed_at = None
        duration_ms = None

    if final_output is None and nodes and nodes[-1]["agent_role"] == "executor":
        final_output = nodes[-1]["output"]

    session.add(
        Run(
            run_id=run_id,
            test_case_id=test_case_id,
            status=status,
            is_correct=is_correct,
            final_output=final_output,
            injected_failure_type=injected_failure_type,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            created_by=created_by,
        )
    )
    session.flush()  # runs must exist before nodes

    for n in nodes:
        session.add(
            Node(
                node_id=n["node_id"],
                run_id=run_id,
                agent_role=n["agent_role"],
                sequence_index=n["sequence_index"],
                input=n["input"],
                output=n["output"],
                expected_output_schema=n["expected_output_schema"],
                tool_calls=n.get("tool_calls") or [],
                token_usage=n.get("token_usage"),
                started_at=_to_datetime(n["started_at"]),
                completed_at=_to_datetime(n["completed_at"]),
                latency_ms=n["latency_ms"],
                model_used=n.get("model_used"),
            )
        )
    session.flush()  # nodes must exist before edges (composite FK)

    for e in data["edges"]:
        session.add(
            Edge(
                edge_id=e["edge_id"],
                run_id=run_id,
                source_node_id=e["source_node_id"],
                target_node_id=e["target_node_id"],
                edge_type=e.get("edge_type", "sequential"),
            )
        )
    session.flush()

    return run_id


def load_trace_dict(session: Session, run_id: str) -> dict:
    try:
        run_id = str(uuid.UUID(str(run_id)))
    except ValueError as exc:
        raise ValueError(f"invalid run_id: {run_id!r}") from exc

    # populate_existing=True forces values to be re-read from the database
    # even if these objects are already in the session's identity map (e.g.
    # right after save_trace). Without it a "reload" in the same session
    # would just echo back the Python objects we wrote.
    run = session.get(Run, run_id, populate_existing=True)
    if run is None:
        raise RunNotFoundError(f"no run with run_id {run_id}")

    node_rows = session.scalars(
        select(Node)
        .where(Node.run_id == run_id)
        .order_by(Node.sequence_index)
        .execution_options(populate_existing=True)
    ).all()
    edge_rows = session.scalars(
        select(Edge).where(Edge.run_id == run_id).execution_options(populate_existing=True)
    ).all()

    seq = {n.node_id: n.sequence_index for n in node_rows}
    parent_of = {e.target_node_id: e.source_node_id for e in edge_rows}

    return {
        "run_id": run.run_id,
        "nodes": [
            {
                "node_id": n.node_id,
                "run_id": n.run_id,
                "agent_role": n.agent_role,
                "sequence_index": n.sequence_index,
                "input": n.input,
                "output": n.output,
                "expected_output_schema": n.expected_output_schema,
                "tool_calls": n.tool_calls,
                "token_usage": n.token_usage,
                "started_at": _to_iso(n.started_at),
                "completed_at": _to_iso(n.completed_at),
                "latency_ms": n.latency_ms,
                "model_used": n.model_used,
                "parent_node_id": parent_of.get(n.node_id),
            }
            for n in node_rows
        ],
        "edges": [
            {
                "edge_id": e.edge_id,
                "run_id": e.run_id,
                "source_node_id": e.source_node_id,
                "target_node_id": e.target_node_id,
                "edge_type": e.edge_type,
            }
            for e in sorted(edge_rows, key=lambda e: seq[e.source_node_id])
        ],
    }


def load_dag(session: Session, run_id: str) -> nx.DiGraph:
    return build_dag(load_trace_dict(session, run_id))
