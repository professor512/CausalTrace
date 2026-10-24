from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.auth import require_api_key
from api.db.models import Run
from api.db.persistence import RunNotFoundError, load_trace_dict, save_trace
from api.deps import get_session
from api.schemas import FailureTypeFilter, RunCreate, RunDetail, RunList, RunStatus, RunSummary
from api.services import LLMUnavailableError, execute_run

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_key)])


def _detail(session: Session, run_id: str) -> RunDetail:
    trace = load_trace_dict(session, run_id)  # raises RunNotFoundError
    run = session.get(Run, run_id)
    data = RunSummary.model_validate(run).model_dump()
    return RunDetail(**data, final_output=run.final_output, nodes=trace["nodes"], edges=trace["edges"])


@router.post("", response_model=RunDetail, status_code=201)
def create_run(
    body: RunCreate,
    session: Session = Depends(get_session),
    client_name: str = Depends(require_api_key),
):
    """CT-1.4.2: run the pipeline (optionally with an injected failure) and store the trace."""
    try:
        trace, run, error = execute_run(body.query, body.injected_failure_type, body.use_llm)
    except LLMUnavailableError as exc:
        raise HTTPException(503, f"LLM unavailable: {exc}") from exc

    if error is not None:
        run_id = save_trace(
            session, trace, status="failed",
            final_output={"error": f"{type(error).__name__}: {error}"},
            injected_failure_type=body.injected_failure_type, created_by=client_name,
        )
        session.commit()
        raise HTTPException(500, detail={"message": "pipeline execution failed", "run_id": run_id})

    run_id = save_trace(
        session, trace, status="completed", final_output=run.final_output,
        injected_failure_type=body.injected_failure_type, created_by=client_name,
    )
    session.commit()
    return _detail(session, run_id)


@router.get("", response_model=RunList)
def list_runs(
    status: Optional[RunStatus] = None,
    injected_failure_type: Optional[FailureTypeFilter] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    """CT-1.4.3: newest first; filters match the indexed columns."""
    stmt = select(Run)
    if status:
        stmt = stmt.where(Run.status == status)
    if injected_failure_type:
        stmt = stmt.where(Run.injected_failure_type == injected_failure_type)
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = session.scalars(
        stmt.order_by(Run.started_at.desc(), Run.run_id).limit(limit).offset(offset)
    ).all()
    return RunList(
        items=[RunSummary.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: UUID, session: Session = Depends(get_session)):
    """CT-1.4.4: full trace (run + nodes + edges)."""
    try:
        return _detail(session, str(run_id))
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc