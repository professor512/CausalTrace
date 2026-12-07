"""
Replay a stored run and score blame — shared by the CLI (CT-2.4.1,
scripts/replay_run.py) and the API (CT-2.4.3, POST /runs/{id}/replay).

    outcome = replay_run(session, run_id, corrector="reference", trials=1)
    outcome.report            # causal_engine.blame.BlameReport
    outcome.replay_batch_id   # set when save=True (CT-2.4.2)

What "correct" means comes from a test case: the run's own `test_case_id`
(runs created from a seed case), or `test_case_name` given explicitly for an
ad-hoc run. In the second case the test case's query must equal the run's
query, so a correctness check can't be applied to a different scenario.

Every replay goes through the CT-2.2 sandbox (via causal_engine.replay), so
replaying a stored refund run never issues a refund.

CT-3.1.7: with `classify=True` (the default) the blamed nodes are then tagged
with a predicted failure type by the Layer 3 classifier
(`classifier.tagging.tag_report`) and the tags are stored with the batch.
Classification is best-effort: if it fails, the replay is still returned and
stored untagged, and the reason is in `ReplayOutcome.classification_error`.
"""
from __future__ import annotations

import sys
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from api.db.models import Run, TestCase  # noqa: E402
from api.db.persistence import RunNotFoundError, load_trace_dict  # noqa: E402
from api.db.replay_store import save_replay_batch  # noqa: E402
from api import services  # noqa: E402  (module ref so tests can monkeypatch get_llm_client)
from causal_engine.llm_resilience import provider_errors  # noqa: E402
from causal_engine.replay import MalformedTraceError  # noqa: E402
from causal_engine.blame import BlameReport, score_trace  # noqa: E402
from causal_engine.intervention import NodeNotFoundError, ReferenceCorrector, get_node  # noqa: E402

CORRECTORS = ("reference", "llm")
MAX_TRIALS = 5


class ReplayRequestError(ValueError):
    """The run can't be replayed as asked (no correctness definition,
    mismatched test case, incomplete run, bad parameters)."""


@dataclass
class ReplayOutcome:
    report: BlameReport
    test_case_id: Optional[str]
    test_case_name: Optional[str]
    replay_batch_id: Optional[str] = None
    classification_error: Optional[str] = None


def correctness_of(case: TestCase) -> dict:
    return {
        "name": case.name,
        "correctness_check_type": case.correctness_check_type,
        "correctness_check_spec": case.correctness_check_spec,
    }




def run_query(trace: dict) -> Optional[str]:
    try:
        return get_node(trace, "planner")["input"].get("query")
    except NodeNotFoundError:
        return None


def resolve_test_case(session: Session, run: Run, trace: dict, test_case_name: Optional[str]) -> TestCase:
    if test_case_name is not None:
        case = session.scalar(select(TestCase).where(TestCase.name == test_case_name))
        if case is None:
            raise ReplayRequestError(f"unknown test_case_name: {test_case_name!r}")
        if run.test_case_id is not None and run.test_case_id != case.test_case_id:
            raise ReplayRequestError("test_case_name does not match the run's own test case; omit it")
        if run_query(trace) != case.query:
            raise ReplayRequestError(
                f"test case {case.name!r} is for a different query than this run; "
                "its correctness check does not apply"
            )
        return case
    if run.test_case_id is None:
        raise ReplayRequestError(
            "run has no test case, so 'correct' is undefined; pass test_case_name for a case "
            "with the same query"
        )
    case = session.get(TestCase, run.test_case_id)
    if case is None:  # FK makes this unreachable, but fail clearly
        raise ReplayRequestError(f"run's test case {run.test_case_id} no longer exists")
    return case


def make_corrector(name: str, *, rpm: float = 0):
    """Raises api.services.LLMUnavailableError for 'llm' without an API key."""
    if name == "reference":
        return ReferenceCorrector()
    if name == "llm":
        from causal_engine.llm_corrector import LLMCorrector

        # pacing, retries and the request deadline live in the resilient client (CT-4.5.4)
        return LLMCorrector(services.get_resilient_client(services.REPLAY_DEADLINE_S),
                            min_interval_s=60.0 / rpm if rpm else 0.0)
    raise ReplayRequestError(f"unknown corrector {name!r}; use one of {CORRECTORS}")


def replay_run(
    session: Session,
    run_id: str,
    *,
    corrector: str = "reference",
    trials: int = 1,
    test_case_name: Optional[str] = None,
    joint_fallback: bool = True,
    rpm: float = 0,
    save: bool = True,
    created_by: str = "unknown",
    classify: bool = True,
) -> ReplayOutcome:
    """Load the run, score every node, and (if `save`) store the batch.
    Flushes only; the caller commits."""
    if not 1 <= trials <= MAX_TRIALS:
        raise ReplayRequestError(f"trials must be between 1 and {MAX_TRIALS}")

    trace = load_trace_dict(session, run_id)  # RunNotFoundError / ValueError
    run = session.get(Run, trace["run_id"])
    if run is None:  # pragma: no cover — load_trace_dict already checked
        raise RunNotFoundError(f"no run with run_id {run_id}")
    if run.status != "completed":
        raise ReplayRequestError(f"run status is {run.status!r}; only completed runs can be replayed")
    try:
        get_node(trace, "executor")
    except NodeNotFoundError as exc:
        raise ReplayRequestError("run has no executor node (incomplete trace)") from exc

    case = resolve_test_case(session, run, trace, test_case_name)
    corr = make_corrector(corrector, rpm=rpm)

    started = datetime.now(timezone.utc)
    try:
        report = score_trace(trace, corr, correctness_of(case), trials=trials, joint_fallback=joint_fallback)
    except MalformedTraceError as exc:
        raise ReplayRequestError(f"the stored trace can't be replayed: {exc}") from exc
    failed_calls = provider_errors(report.to_dict())
    if failed_calls:  # CT-4.5.4: the provider's outage, not the model's corrections
        raise services.LLMUnavailableError(
            f"the LLM call failed in {len(failed_calls)} correction(s) (first: {failed_calls[0][:160]}); "
            "nothing was saved. Retry later, or use the reference corrector.")
    classification_error = classify_report_in_place(report, trace) if classify else None
    finished = datetime.now(timezone.utc)

    outcome = ReplayOutcome(report=report, test_case_id=case.test_case_id, test_case_name=case.name,
                            classification_error=classification_error)
    if save:
        outcome.replay_batch_id = save_replay_batch(
            session, report, test_case_id=case.test_case_id, created_by=created_by,
            started_at=started, completed_at=finished,
        )
    return outcome


def classify_report_in_place(report: BlameReport, trace: dict) -> Optional[str]:
    """Tag `report` with failure types (CT-3.1.7). Returns None on success,
    else the error text (the report is left untagged)."""
    try:
        from classifier.tagging import tag_report

        tag_report(report, trace)
    except Exception as exc:  # noqa: BLE001 - classification must never lose a replay
        warnings.warn(f"failure classification skipped: {exc!r}", RuntimeWarning)
        return f"{type(exc).__name__}: {exc}"
    return None


def create_run_from_case(session: Session, case_name: str, *, created_by: str = "cli") -> str:
    """Run one stored test case through the pipeline and save it (what
    POST /runs with test_case_name does). Lets the CLI create a run to
    replay in one step. Flushes only."""
    from api.db.persistence import save_trace
    from causal_engine.correctness import check_correctness

    case = session.scalar(select(TestCase).where(TestCase.name == case_name))
    if case is None:
        raise ReplayRequestError(f"unknown test case {case_name!r} (is the database seeded?)")
    trace, run, error = services.execute_run(case.query, case.failure_type, False, case.pipeline_kwargs)
    if error is not None:
        raise ReplayRequestError(f"pipeline failed for {case_name!r}: {error}")
    is_correct = check_correctness(run.final_output, case.correctness_check_type, case.correctness_check_spec)
    return save_trace(
        session, trace, status="completed", final_output=run.final_output, is_correct=is_correct,
        injected_failure_type=case.failure_type, test_case_id=case.test_case_id, created_by=created_by,
    )
