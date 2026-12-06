from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.auth import require_api_key
from api.db.models import Run, TestCase
from api.db.persistence import RunNotFoundError, load_trace_dict, save_trace
from api.db.explanation_store import ExplanationNotFoundError, list_explanations, load_explanation
from api.db.replay_store import ReplayBatchNotFoundError, list_replay_batches, load_replay_batch
from api.deps import get_session
from api.explain_service import ExplainRequestError, NoReplayError, explain_run
from api.replay_service import ReplayRequestError, replay_run
from api.schemas import (
    ExplainCreate,
    ExplanationList,
    ExplanationOut,
    FailureTypeFilter,
    ReplayBatchDetail,
    ReplayBatchList,
    ReplayCreate,
    RunCreate,
    RunDetail,
    RunList,
    RunStatus,
    RunSummary,
)
from api.services import LLMUnavailableError, execute_run
from causal_engine.correctness import check_correctness

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_key)])


def _detail(session: Session, run_id: str) -> RunDetail:
    trace = load_trace_dict(session, run_id)  # raises RunNotFoundError
    run = session.get(Run, run_id)
    data = RunSummary.model_validate(run).model_dump()
    return RunDetail(**data, final_output=run.final_output, nodes=trace["nodes"], edges=trace["edges"])


def _resolve_test_case(session: Session, body: RunCreate) -> Optional[TestCase]:
    """CT-1.7.3: look up the case; the case is authoritative for query + injection."""
    if body.test_case_name is None:
        return None
    case = session.scalar(select(TestCase).where(TestCase.name == body.test_case_name))
    if case is None:
        raise HTTPException(422, f"unknown test_case_name: {body.test_case_name!r}")
    if body.query is not None and body.query != case.query:
        raise HTTPException(422, "query does not match the test case's query; omit it to use the case's")
    if body.injected_failure_type is not None and body.injected_failure_type != case.failure_type:
        raise HTTPException(422, "injected_failure_type does not match the test case; omit it to use the case's")
    return case


@router.post("", response_model=RunDetail, status_code=201)
def create_run(
    body: RunCreate,
    session: Session = Depends(get_session),
    client_name: str = Depends(require_api_key),
):
    """CT-1.4.2 / CT-1.7.3: run the pipeline (optionally from a stored test
    case, which also sets test_case_id and is_correct) and store the trace."""
    case = _resolve_test_case(session, body)
    if case is not None:
        query, failure_type, pipeline_kwargs = case.query, case.failure_type, case.pipeline_kwargs
    else:
        query, failure_type, pipeline_kwargs = body.query, body.injected_failure_type, None

    try:
        trace, run, error = execute_run(query, failure_type, body.use_llm, pipeline_kwargs)
    except LLMUnavailableError as exc:
        raise HTTPException(503, f"LLM unavailable: {exc}") from exc

    test_case_id = case.test_case_id if case is not None else None

    if error is not None:
        run_id = save_trace(
            session, trace, status="failed",
            final_output={"error": f"{type(error).__name__}: {error}"},
            injected_failure_type=failure_type, test_case_id=test_case_id, created_by=client_name,
        )
        session.commit()
        raise HTTPException(500, detail={"message": "pipeline execution failed", "run_id": run_id})

    is_correct = (
        check_correctness(run.final_output, case.correctness_check_type, case.correctness_check_spec)
        if case is not None
        else None
    )
    run_id = save_trace(
        session, trace, status="completed", final_output=run.final_output,
        is_correct=is_correct, injected_failure_type=failure_type,
        test_case_id=test_case_id, created_by=client_name,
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

# ---------------------------------------------------------------------
# CT-2.4.3 — counterfactual replay + blame scores
# ---------------------------------------------------------------------
@router.post("/{run_id}/replay", response_model=ReplayBatchDetail, status_code=201)
def replay(
    run_id: UUID,
    body: Optional[ReplayCreate] = Body(default=None),
    session: Session = Depends(get_session),
    client_name: str = Depends(require_api_key),
):
    """Correct every node one at a time, replay downstream in the
    side-effect sandbox, score blame, tag blamed nodes with a predicted
    failure type (CT-3.1.7, unless classify=false), and store the batch (CT-2.4.2).
    Synchronous: with the LLM corrector this can take minutes."""
    body = body or ReplayCreate()
    try:
        outcome = replay_run(
            session, str(run_id),
            corrector=body.corrector, trials=body.trials, test_case_name=body.test_case_name,
            joint_fallback=body.joint_fallback, created_by=client_name, classify=body.classify,
        )
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc
    except ReplayRequestError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LLMUnavailableError as exc:
        raise HTTPException(503, f"LLM unavailable: {exc}") from exc
    session.commit()
    return load_replay_batch(session, str(run_id), outcome.replay_batch_id)


@router.get("/{run_id}/replays", response_model=ReplayBatchList)
def list_replays(
    run_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    """Every stored replay of this run, newest first."""
    try:
        items, total = list_replay_batches(session, str(run_id), limit=limit, offset=offset)
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc
    return ReplayBatchList(items=items, total=total, limit=limit, offset=offset)


@router.get("/{run_id}/replays/{replay_batch_id}", response_model=ReplayBatchDetail)
def get_replay(run_id: UUID, replay_batch_id: UUID, session: Session = Depends(get_session)):
    """One stored replay: verdict + per-node blame scores."""
    try:
        return load_replay_batch(session, str(run_id), str(replay_batch_id))
    except ReplayBatchNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------------------------------------------------------------
# CT-3.2.5 — grounded root-cause explanation
# ---------------------------------------------------------------------
@router.post("/{run_id}/explain", response_model=ExplanationOut, status_code=201)
def explain(
    run_id: UUID,
    body: Optional[ExplainCreate] = Body(default=None),
    session: Session = Depends(get_session),
    client_name: str = Depends(require_api_key),
):
    """Explain a replay batch (default: the run's newest) in plain language,
    from its causal-test result only, with every sentence citing the facts it
    uses (CT-3.2.1-3.2.3). 409 if the run was never replayed."""
    body = body or ExplainCreate()
    try:
        outcome = explain_run(
            session, str(run_id), replay_batch_id=body.replay_batch_id,
            generator=body.generator, created_by=client_name,
        )
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc
    except ReplayBatchNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except NoReplayError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (ExplainRequestError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except LLMUnavailableError as exc:
        raise HTTPException(503, f"LLM unavailable: {exc}") from exc
    session.commit()
    return load_explanation(session, str(run_id), outcome.explanation_id)


@router.get("/{run_id}/explanations", response_model=ExplanationList)
def list_run_explanations(
    run_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    """Every stored explanation of this run, newest first."""
    try:
        items, total = list_explanations(session, str(run_id), limit=limit, offset=offset)
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc
    return ExplanationList(items=items, total=total, limit=limit, offset=offset)


@router.get("/{run_id}/explanations/{explanation_id}", response_model=ExplanationOut)
def get_run_explanation(run_id: UUID, explanation_id: UUID, session: Session = Depends(get_session)):
    try:
        return load_explanation(session, str(run_id), str(explanation_id))
    except ExplanationNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
