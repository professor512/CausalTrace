"""
Explanation storage — CausalTrace (CT-3.2.5)

    explanation_id = save_explanation(session, run_id, replay_batch_id, explanation, created_by=...)
    detail         = load_explanation(session, run_id, explanation_id)
    items, total   = list_explanations(session, run_id, limit=50, offset=0)   # newest first

One `explanations` row per generated explanation (Data Model §10), linked to
the replay batch whose causal-test result it explains. Flushes only; the
caller commits.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db.models import Explanation, Run
from api.db.persistence import RunNotFoundError


class ExplanationNotFoundError(LookupError):
    pass


def save_explanation(session: Session, run_id: str, replay_batch_id: str, explanation,
                     *, created_by: str = "unknown", generated_at: Optional[datetime] = None) -> str:
    row = Explanation(
        run_id=run_id,
        replay_batch_id=replay_batch_id,
        text=explanation.text,
        claims=list(explanation.claims),
        referenced_fields=list(explanation.referenced_fields),
        facts=dict(explanation.facts),
        generator=explanation.generator,
        model_used=explanation.model_used,
        prompt_version=explanation.prompt_version,
        guardrail=dict(explanation.guardrail),
        token_usage=explanation.token_usage,
        created_by=created_by,
        generated_at=generated_at or datetime.now(timezone.utc),
    )
    session.add(row)
    session.flush()
    return row.explanation_id


def _to_dict(row: Explanation) -> dict:
    return {
        "explanation_id": row.explanation_id,
        "run_id": row.run_id,
        "replay_batch_id": row.replay_batch_id,
        "text": row.text,
        "claims": row.claims,
        "referenced_fields": row.referenced_fields,
        "facts": row.facts,
        "generator": row.generator,
        "model_used": row.model_used,
        "prompt_version": row.prompt_version,
        "guardrail": row.guardrail,
        "token_usage": row.token_usage,
        "flagged_unsupported": row.flagged_unsupported,
        "created_by": row.created_by,
        "generated_at": row.generated_at,
    }


def load_explanation(session: Session, run_id: str, explanation_id: str) -> dict:
    row = session.get(Explanation, explanation_id, populate_existing=True)
    if row is None or row.run_id != run_id:
        raise ExplanationNotFoundError(f"no explanation {explanation_id} for run {run_id}")
    return _to_dict(row)


def list_explanations(session: Session, run_id: str, limit: int = 50, offset: int = 0) -> tuple[list, int]:
    if session.get(Run, run_id) is None:
        raise RunNotFoundError(f"no run with run_id {run_id}")
    total = session.scalar(select(func.count()).select_from(Explanation).where(Explanation.run_id == run_id))
    rows = session.scalars(
        select(Explanation).where(Explanation.run_id == run_id)
        .order_by(Explanation.generated_at.desc()).limit(limit).offset(offset)
        .execution_options(populate_existing=True)
    ).all()
    return [_to_dict(r) for r in rows], total or 0


__all__ = ["ExplanationNotFoundError", "list_explanations", "load_explanation", "save_explanation"]
