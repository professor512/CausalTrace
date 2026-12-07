from datetime import datetime, timezone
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
from api.feedback import FeedbackError
from api.feedback_service import FeedbackConflictError, record_feedback
from api.explain_service import ExplainRequestError, NoReplayError, explain_run
from api.replay_service import ReplayRequestError, replay_run
from api.schemas import (
    AgentDrilldown,
    AgentRole,
    ExplainCreate,
    ExplanationList,
    ExplanationOut,
    FeedbackCreate,
    FailureTypeFilter,
    ReplayBatchDetail,
    ReplayBatchList,
    ReplayCreate,
    RunCreate,
    RunDetail,
    RunList,
    RunSort,
    RunStatus,
    RunSummary,
    SortOrder,
)
from api.services import LLMUnavailableError, execute_run
from causal_engine.llm_resilience import DeadlineExceeded, StopRun
from causal_engine.correctness import check_correctness
from drilldown import build_drilldown
from drilldown.view import AgentNotInRunError

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_key)])


def _stopped(exc: StopRun) -> HTTPException:
    """CT-4.5.4: an LLM request stopped before it could finish correctly
    (daily quota used up, key rejected, time budget spent). Nothing was saved."""
    if isinstance(exc, DeadlineExceeded):
        return HTTPException(504, f"LLM request took too long: {exc}")
    return HTTPException(503, f"LLM unavailable: {exc}")


def _summary(run: Run, test_case_name: Optional[str]) -> RunSummary:
    return RunSummary.model_validate(run).model_copy(update={"test_case_name": test_case_name})


def _test_case_name(session: Session, run: Run) -> Optional[str]:
    if run.test_case_id is None:
        return None
    return session.scalar(select(TestCase.name).where(TestCase.test_case_id == run.test_case_id))


def _detail(session: Session, run_id: str) -> RunDetail:
    trace = load_trace_dict(session, run_id)  # raises RunNotFoundError
    run = session.get(Run, run_id)
    data = _summary(run, _test_case_name(session, run)).model_dump()
    return RunDetail(**data, final_output=run.final_output, nodes=trace["nodes"], edges=trace["edges"])


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    """Query datetimes without an offset are read as UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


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
    except StopRun as exc:
        raise _stopped(exc) from exc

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
    is_correct: Optional[bool] = None,
    started_from: Optional[datetime] = None,
    started_to: Optional[datetime] = None,
    sort: RunSort = "started_at",
    order: SortOrder = "desc",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    """CT-1.4.3: newest first; filters match the indexed columns.

    CT-3.4.3 (all optional; the defaults keep the original behaviour):
    `is_correct` filters by outcome; `started_from` (inclusive) /
    `started_to` (exclusive) bound `started_at`, read as UTC without an
    offset; `sort` = started_at | duration_ms, `order` = asc | desc, runs
    without a duration last, ties broken by newest then run_id. Each item
    carries its `test_case_name`."""
    started_from, started_to = _utc(started_from), _utc(started_to)
    if started_from and started_to and started_from >= started_to:
        raise HTTPException(422, "started_from must be earlier than started_to")
    filters = []
    if status:
        filters.append(Run.status == status)
    if injected_failure_type:
        filters.append(Run.injected_failure_type == injected_failure_type)
    if is_correct is not None:
        filters.append(Run.is_correct.is_(is_correct))
    if started_from:
        filters.append(Run.started_at >= started_from)
    if started_to:
        filters.append(Run.started_at < started_to)

    total = session.scalar(select(func.count()).select_from(Run).where(*filters))
    column = Run.duration_ms if sort == "duration_ms" else Run.started_at
    primary = (column.asc() if order == "asc" else column.desc()).nulls_last()
    rows = session.execute(
        select(Run, TestCase.name)
        .outerjoin(TestCase, Run.test_case_id == TestCase.test_case_id)
        .where(*filters)
        .order_by(primary, Run.started_at.desc(), Run.run_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return RunList(
        items=[_summary(run, name) for run, name in rows], total=total or 0, limit=limit, offset=offset
    )


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: UUID, session: Session = Depends(get_session)):
    """CT-1.4.4: full trace (run + nodes + edges)."""
    try:
        return _detail(session, str(run_id))
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc

# ---------------------------------------------------------------------
# CT-5.6.1 — user feedback: defines "correct" for an ad-hoc run
# ---------------------------------------------------------------------
@router.post("/{run_id}/feedback", response_model=RunDetail)
def feedback(run_id: UUID, body: FeedbackCreate, session: Session = Depends(get_session)):
    """The user judges an ad-hoc run's answer (the dashboard chat page). Creates
    or updates the run's own test case `user-feedback-<run_id>`, links the run
    to it and sets `is_correct`, so the run can then be replayed. 409 for runs
    created from a stored test case (that case already defines "correct")."""
    try:
        record_feedback(session, str(run_id), verdict=body.verdict,
                        expected_answer=body.expected_answer, match=body.match)
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc
    except FeedbackConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    session.commit()
    return _detail(session, str(run_id))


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
    except StopRun as exc:
        session.rollback()
        raise _stopped(exc) from exc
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
    except StopRun as exc:
        session.rollback()
        raise _stopped(exc) from exc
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


# ---------------------------------------------------------------------
# CT-4.1 — agent drill-down (Screen 3)
# ---------------------------------------------------------------------
@router.get("/{run_id}/agents/{role}", response_model=AgentDrilldown)
def get_agent(
    run_id: UUID,
    role: AgentRole,
    replay_batch_id: Optional[UUID] = Query(None, description="default: the run's newest replay"),
    session: Session = Depends(get_session),
):
    """One agent of a run: its input and output, metadata, and (once the run
    has been replayed) the corrected output side by side, why the wrong
    output was produced, how the correction propagates downstream and a
    suggested fix, all computed from recorded values (drilldown/)."""
    try:
        detail = _detail(session, str(run_id))
        if replay_batch_id is None:
            items, _ = list_replay_batches(session, str(run_id), limit=1)
            batch_id = items[0]["replay_batch_id"] if items else None
        else:
            batch_id = str(replay_batch_id)
        batch = load_replay_batch(session, str(run_id), batch_id) if batch_id else None
    except RunNotFoundError as exc:
        raise HTTPException(404, f"no run with run_id {run_id}") from exc
    except ReplayBatchNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    data = detail.model_dump(mode="json")
    trace = {"run_id": data["run_id"], "nodes": data["nodes"], "edges": data["edges"]}
    try:
        return build_drilldown(trace, data, batch, role)
    except AgentNotInRunError as exc:
        raise HTTPException(404, str(exc)) from exc
