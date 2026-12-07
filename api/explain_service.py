"""
Explain a stored run — CausalTrace (CT-3.2.5)

Shared by `POST /runs/{id}/explain` and `scripts/explain_run.py`:

    outcome = explain_run(session, run_id)                          # latest replay batch, LLM
    outcome = explain_run(session, run_id, replay_batch_id=..., generator="template")

Steps: pick the replay batch (the given one, else the run's newest), load its
stored report with the CT-3.1.7 failure-type tags (`load_replay_batch`),
build the fact sheet from it (explain.facts — the only input), generate
(explain.generator, guarded), store one `explanations` row. Flushes only;
the caller commits.

Never touches node inputs/outputs: the explanation is derived from the
replay batch alone (Data Model §10 design note).
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT), str(_ROOT / "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from api import services  # noqa: E402  (module ref so tests can monkeypatch get_llm_client)
from api.db.explanation_store import load_explanation, save_explanation  # noqa: E402
from api.db.replay_store import list_replay_batches, load_replay_batch  # noqa: E402
from explain.facts import build_facts  # noqa: E402
from explain.generator import GENERATORS, LLMExplainer, template_explanation  # noqa: E402
from causal_engine.llm_resilience import StopRun  # noqa: E402


class ExplainRequestError(ValueError):
    """Bad request (unknown generator)."""


class NoReplayError(LookupError):
    """The run has no replay batch to explain yet."""


@dataclass
class ExplainOutcome:
    explanation_id: Optional[str]
    replay_batch_id: str
    explanation: object  # explain.generator.Explanation


def explain_run(session: Session, run_id: str, *, replay_batch_id: Optional[str] = None,
                generator: str = "llm", created_by: str = "unknown", save: bool = True,
                llm_client=None) -> ExplainOutcome:
    if generator not in GENERATORS:
        raise ExplainRequestError(f"unknown generator {generator!r}; use one of {GENERATORS}")
    if replay_batch_id is None:
        items, _ = list_replay_batches(session, run_id, limit=1)  # raises RunNotFoundError
        if not items:
            raise NoReplayError(f"run {run_id} has no replay batch; POST /runs/{run_id}/replay first")
        replay_batch_id = items[0]["replay_batch_id"]
    batch = load_replay_batch(session, run_id, replay_batch_id)  # raises ReplayBatchNotFoundError

    facts = build_facts(batch)
    if generator == "template":
        explanation = template_explanation(facts)
    else:
        client = llm_client if llm_client is not None else services.get_resilient_client(
            services.EXPLAIN_DEADLINE_S)  # LLMUnavailableError
        try:
            explanation = LLMExplainer(client).explain(facts)
        except StopRun as exc:
            # CT-4.5.4: quota used up / key rejected / time budget spent. Unlike a
            # blame score, an explanation has an honest fallback: the template, built
            # from the same facts and checked by the same guardrails, with the reason.
            explanation = template_explanation(facts, fallback_reason=f"LLM stopped: {exc}")

    explanation_id = None
    if save:
        explanation_id = save_explanation(session, run_id, replay_batch_id, explanation, created_by=created_by)
    return ExplainOutcome(explanation_id=explanation_id, replay_batch_id=replay_batch_id, explanation=explanation)


def stored(session: Session, run_id: str, outcome: ExplainOutcome) -> dict:
    return load_explanation(session, run_id, outcome.explanation_id)


__all__ = ["ExplainOutcome", "ExplainRequestError", "NoReplayError", "explain_run", "stored"]
