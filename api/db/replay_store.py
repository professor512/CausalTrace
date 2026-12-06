"""
Replay result persistence — CausalTrace (CT-2.4.2)

    save_replay_batch(session, report, ...)  -> replay_batch_id
        One `replay_batches` row (run-level verdict, root causes, corrector,
        the full BlameReport as JSON) plus one `replay_results` row per node
        the corrector produced an output for. Flushes only; the caller owns
        commit/rollback, as in persistence.py.

    load_replay_batch(session, run_id, replay_batch_id) -> dict
    list_replay_batches(session, run_id)                 -> list[dict]
        Read back the shape the API returns (api/schemas.py ReplayBatch*).

Mapping (Data Model §8):
    replay_results.corrected_output            NodeBlame.corrected_output
    replay_results.outcome_after_intervention  NodeBlame.outcome_after_intervention
    replay_results.blame_score                 NodeBlame.blame
    replay_results.model_used                  NodeBlame.model_used
A node whose correction failed on every trial was not tested: it has no
corrected output, so it gets no replay_results row (the columns are NOT
NULL). It still appears in the batch's `report.nodes` with its errors.

The counterfactual traces themselves are not stored as `runs` (they would
pollute the run list). Each node's counterfactual final answer is kept in
`report.nodes[].replayed_final_output`.

CT-3.1.7: when the report was tagged by the failure classifier
(`classifier.tagging.tag_report`), one `classification_results` row is
written per tagged (blamed) node, in the same flush, linked to the batch:
predicted type, confidence, all class probabilities, the feature vector the
model saw and the model version (Data Model §9). Loading a batch returns
each node's `predicted_failure_type` / `failure_type_confidence` /
`failure_type_probabilities` from those rows plus their `classification_id`.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db.models import ClassificationResult, ReplayBatch, ReplayResult, Run, TestCase
from api.db.persistence import RunNotFoundError


class ReplayBatchNotFoundError(LookupError):
    """No replay batch with this id exists for this run."""


def _uuid(value, what: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"invalid {what}: {value!r}") from exc


def _batch_model(report) -> Optional[str]:
    for n in report.nodes:
        if n.model_used:
            return n.model_used
    return None


def save_replay_batch(
    session: Session,
    report,
    *,
    test_case_id: Optional[str] = None,
    created_by: str = "unknown",
    started_at: Optional[datetime] = None,
    completed_at: Optional[datetime] = None,
) -> str:
    """Persist one `causal_engine.blame.BlameReport` for its run."""
    run_id = _uuid(report.run_id, "run_id")
    if session.get(Run, run_id) is None:
        raise RunNotFoundError(f"no run with run_id {run_id}")

    completed_at = completed_at or datetime.now(timezone.utc)
    started_at = started_at or completed_at
    batch = ReplayBatch(
        replay_batch_id=str(uuid.uuid4()),
        run_id=run_id,
        test_case_id=test_case_id,
        corrector=report.corrector,
        model_used=_batch_model(report),
        trials_per_node=report.trials_per_node,
        verdict=report.verdict,
        original_correct=report.original_correct,
        primary_root_cause=report.primary_root_cause,
        root_causes=list(report.root_causes),
        report=report.to_dict(),
        created_by=created_by,
        started_at=started_at,
        completed_at=completed_at,
        duration_ms=max(0, int((completed_at - started_at).total_seconds() * 1000)),
    )
    session.add(batch)
    session.flush()  # batch must exist before its results (composite FK)

    for n in report.nodes:
        if n.corrected_output is None:  # never tested: correction failed on every trial
            continue
        session.add(
            ReplayResult(
                run_id=run_id,
                node_id=n.node_id,
                replay_batch_id=batch.replay_batch_id,
                corrected_output=n.corrected_output,
                outcome_after_intervention=bool(n.outcome_after_intervention),
                blame_score=float(n.blame),
                model_used=n.model_used or report.corrector,
                replayed_at=completed_at,
            )
        )
    for c in getattr(report, "classifications", None) or []:  # CT-3.1.7
        session.add(
            ClassificationResult(
                run_id=run_id,
                node_id=c.node_id,
                replay_batch_id=batch.replay_batch_id,
                predicted_failure_type=c.predicted_failure_type,
                confidence=float(c.confidence),
                probabilities=dict(c.probabilities),
                features_snapshot=dict(c.features_snapshot),
                model_version=c.model_version,
                classified_at=completed_at,
            )
        )
    session.flush()
    return batch.replay_batch_id


def _summary(batch: ReplayBatch, test_case_name: Optional[str]) -> dict:
    return {
        "replay_batch_id": batch.replay_batch_id,
        "run_id": batch.run_id,
        "test_case_name": test_case_name,
        "corrector": batch.corrector,
        "model_used": batch.model_used,
        "trials_per_node": batch.trials_per_node,
        "verdict": batch.verdict,
        "original_correct": batch.original_correct,
        "primary_root_cause": batch.primary_root_cause,
        "root_causes": batch.root_causes,
        "created_by": batch.created_by,
        "started_at": batch.started_at,
        "completed_at": batch.completed_at,
        "duration_ms": batch.duration_ms,
        # CT-3.1.7 (from the stored report; None for batches saved untagged)
        "failure_type": (batch.report or {}).get("failure_type"),
        "classifier": (batch.report or {}).get("classifier"),
    }


def load_replay_batch(session: Session, run_id: str, replay_batch_id: str) -> dict:
    run_id = _uuid(run_id, "run_id")
    replay_batch_id = _uuid(replay_batch_id, "replay_batch_id")
    batch = session.get(ReplayBatch, replay_batch_id, populate_existing=True)
    if batch is None or batch.run_id != run_id:
        raise ReplayBatchNotFoundError(f"no replay batch {replay_batch_id} for run {run_id}")

    name = session.scalar(select(TestCase.name).where(TestCase.test_case_id == batch.test_case_id)) \
        if batch.test_case_id else None
    stored = {
        r.node_id: r
        for r in session.scalars(
            select(ReplayResult)
            .where(ReplayResult.replay_batch_id == replay_batch_id)
            .execution_options(populate_existing=True)
        )
    }
    tags = {
        c.node_id: c
        for c in session.scalars(
            select(ClassificationResult)
            .where(ClassificationResult.replay_batch_id == replay_batch_id)
            .execution_options(populate_existing=True)
        )
    }
    report = batch.report
    nodes = []
    for n in report["nodes"]:
        row = stored.get(n["node_id"])
        tag = tags.get(n["node_id"])
        nodes.append({
            **n,
            "replay_id": row.replay_id if row else None,
            "classification_id": tag.classification_id if tag else None,
            "predicted_failure_type": tag.predicted_failure_type if tag else None,
            "failure_type_confidence": tag.confidence if tag else None,
            "failure_type_probabilities": tag.probabilities if tag else None,
        })
    return {
        **_summary(batch, name),
        "nodes": nodes,
        "contributors": report.get("contributors", []),
        "tie": report.get("tie", False),
        "tie_break": report.get("tie_break"),
        "joint": report.get("joint"),
        "cost": report.get("cost", {}),
        "suppressed_side_effects": report.get("suppressed_side_effects", 0),
    }


def list_replay_batches(session: Session, run_id: str, limit: int = 50, offset: int = 0) -> tuple[list, int]:
    """Newest first. Returns (summaries, total)."""
    run_id = _uuid(run_id, "run_id")
    if session.get(Run, run_id) is None:
        raise RunNotFoundError(f"no run with run_id {run_id}")
    stmt = select(ReplayBatch, TestCase.name).outerjoin(
        TestCase, TestCase.test_case_id == ReplayBatch.test_case_id
    ).where(ReplayBatch.run_id == run_id)
    total = session.scalar(
        select(func.count()).select_from(ReplayBatch).where(ReplayBatch.run_id == run_id)
    )
    rows = session.execute(
        stmt.order_by(ReplayBatch.started_at.desc(), ReplayBatch.replay_batch_id).limit(limit).offset(offset)
    ).all()
    return [_summary(b, name) for b, name in rows], total
