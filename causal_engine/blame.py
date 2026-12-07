"""
Blame scoring — CausalTrace causal engine (CT-2.3.1–2.3.5)

Turns single-node counterfactual tests into one blame score per node:

    report = score_trace(trace, ReferenceCorrector(), test_case)
    report.root_causes        -> ["retriever"]
    report.percentages()      -> {"planner": 0.0, "retriever": 100.0, ...}

Pipeline
--------
1. Try every node, one at a time (CT-2.3.1, `intervene_each_node`): for each node
   recorded in the trace, ask the corrector for its corrected output, replay
   everything downstream, and check the final answer. Repeat `trials` times
   per node (useful for stochastic correctors such as the LLM; deterministic
   correctors need 1). If the corrector decides the node is already right
   (`Intervention.changed` is False), no replay runs: do(X = x_actual) is the
   identity, so the outcome is the original outcome by definition.

2. Score (CT-2.3.2, `compute_blame`, a pure function):

       sufficiency_i = fixes_i / valid_trials_i          in [0, 1]
       blame_i       = sufficiency_i / sum_j sufficiency_j

   `sufficiency_i` estimates the probability that correcting node i alone
   makes the final answer correct, given the run failed: an empirical
   *probability of sufficiency* (Pearl's PS) under the corrector's
   intervention distribution. Normalising gives shares that sum to 1, so
   the dashboard can say "retriever 82%". The raw sufficiency is kept next
   to the share, because normalising hides absolute strength: a node that
   fixes 1 trial in 10 still gets 100% if no other node ever fixes.

3. Edge cases (CT-2.3.5):
   * Run was correct  -> verdict `not_failed`, all blame 0. The loop still
     runs and reports `breaks` (a "correction" that made a correct run
     wrong is a corrector-quality signal, never blame).
   * Several nodes fix alone -> blame is split by sufficiency;
     `contributors` lists every node with blame > 0.
   * Ties at the top -> every tied node is in `root_causes`; `primary_root_cause`
     is the most upstream one (tie_break "upstream_first"). If fixing an
     upstream node is enough, a downstream node that also "fixes" it is
     compensating for bad input, not originating the error.
   * No single node fixes it -> joint fallback (`repair_jointly`). Faults can
     mask each other: with a wrong policy upstream, a truncated critic gives
     the same answer as a healthy one, so the corrector sees nothing to fix
     there. The fallback therefore corrects *progressively*: walk the
     pipeline, correct each node given the inputs it receives in the
     already-repaired world, replay, and stop once the answer is correct.
     The repaired set R is jointly sufficient. Each member is then tested for
     necessity by repeating the walk with that one node left uncorrected;
     blame is split equally among the necessary members (verdict
     `joint_cause`). If no member is individually necessary (redundant
     faults), it is split equally across R. This is bounded (at most |R|+1
     walks, |R| <= 5) and is not general combinatorial attribution, which
     stays out of v1 scope.
   * Even the joint repair fails -> `unattributed`, all blame 0 (fault not
     in any node's output, or the corrector cannot find it).
   * The corrector failed on some nodes and nothing was attributed ->
     `inconclusive`: the untested node can't be ruled out.

Safety: every replay goes through `replay_from`, so CT-2.2's sandbox applies
to every trial. `CorrectionError` on one trial is recorded and scoring goes
on; `LiveToolCallBlocked` is never caught.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.correctness import check_correctness  # noqa: E402
from causal_engine.intervention import (  # noqa: E402
    CorrectionError,
    Corrector,
    TraceLike,
    as_trace_dict,
    get_node,
)
from causal_engine.outcome import BROKE, FIXED, STILL_CORRECT, compare_outcome  # noqa: E402
from causal_engine.replay import AGENT_SEQUENCE, ReplayedRun, replay_from, validate_trace  # noqa: E402

# Run-level verdicts
NOT_FAILED = "not_failed"
ROOT_CAUSE = "root_cause"
JOINT_CAUSE = "joint_cause"
UNATTRIBUTED = "unattributed"
INCONCLUSIVE = "inconclusive"

TIE_BREAK = "upstream_first"
_EPS = 1e-9


def _order(role: str) -> int:
    return AGENT_SEQUENCE.index(role) if role in AGENT_SEQUENCE else len(AGENT_SEQUENCE)


def _is_correct(final_output: Optional[dict], test_case: Mapping[str, Any]) -> bool:
    if final_output is None:
        return False
    return check_correctness(
        final_output, test_case["correctness_check_type"], test_case["correctness_check_spec"]
    )


# =====================================================================
# Evidence
# =====================================================================
@dataclass
class Trial:
    """One corrector call on one node, plus its replay outcome."""

    status: Optional[str]  # outcome status; None when the correction failed
    changed: bool = False
    corrected_output: Optional[dict] = None
    model_used: Optional[str] = None
    token_usage: Optional[dict] = None
    output_changed: bool = False  # did the final output differ at all?
    final_output: Optional[dict] = None  # the counterfactual final answer
    error: Optional[str] = None
    replay: Optional[ReplayedRun] = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "changed": self.changed,
            "corrected_output": self.corrected_output,
            "model_used": self.model_used,
            "token_usage": self.token_usage,
            "output_changed": self.output_changed,
            "final_output": self.final_output,
            "error": self.error,
            "replay_run_id": self.replay.trace.run_id if self.replay else None,
        }


@dataclass
class NodeEvidence:
    """All single-node trials for one node."""

    node_id: str
    agent_role: str
    trials: list = field(default_factory=list)

    @property
    def valid(self) -> list:
        return [t for t in self.trials if t.ok]

    @property
    def fixes(self) -> int:
        return sum(t.status == FIXED for t in self.valid)

    @property
    def breaks(self) -> int:
        return sum(t.status == BROKE for t in self.valid)

    @property
    def correction_failed(self) -> bool:
        return bool(self.trials) and not self.valid

    @property
    def changed(self) -> bool:
        return any(t.changed for t in self.valid)

    @property
    def sufficiency(self) -> float:
        return self.fixes / len(self.valid) if self.valid else 0.0

    @property
    def influence(self) -> float:
        """Share of valid trials that changed the final output at all
        (a diagnostic for unattributed runs, never blame)."""
        return sum(t.output_changed for t in self.valid) / len(self.valid) if self.valid else 0.0

    def representative(self) -> Optional[Trial]:
        """The trial CT-2.4.2 persists: first fixing trial, else first valid."""
        for t in self.valid:
            if t.status == FIXED:
                return t
        return self.valid[0] if self.valid else None


@dataclass
class JointRepair:
    """Result of the CT-2.3.5 joint fallback."""

    repaired: list           # roles corrected, in pipeline order
    fixed: bool              # did correcting all of them fix the run?
    necessary: list = field(default_factory=list)   # roles whose omission breaks the fix
    leave_one_out: dict = field(default_factory=dict)  # role -> still fixed without it?
    steps: list = field(default_factory=list)       # walk log for the full repair
    # cost of the fallback itself (all walks), added to the report's totals
    n_corrections: int = 0
    n_replays: int = 0
    token_usage: Optional[dict] = None
    suppressed_side_effects: int = 0

    @property
    def blamed(self) -> list:
        if not self.fixed:
            return []
        return self.necessary or list(self.repaired)

    def to_dict(self) -> dict:
        return {
            "repaired": self.repaired,
            "fixed": self.fixed,
            "necessary": self.necessary,
            "leave_one_out": self.leave_one_out,
            "blamed": self.blamed,
            "steps": self.steps,
            "cost": {"n_corrections": self.n_corrections, "n_replays": self.n_replays,
                     "token_usage": self.token_usage},
        }


# =====================================================================
# CT-2.3.1 — try every node, one at a time
# =====================================================================
def intervene_each_node(
    trace: TraceLike,
    corrector: Corrector,
    test_case: Mapping[str, Any],
    *,
    trials: int = 1,
    agents: Optional[Mapping[str, Callable[..., dict]]] = None,
    llm_client: Any = None,
) -> list:
    """Single-node counterfactual tests for every recorded node, in pipeline
    order. Returns one `NodeEvidence` per node."""
    if trials < 1:
        raise ValueError("trials must be >= 1")
    td = as_trace_dict(trace)
    original_final = get_node(td, "executor")["output"]
    nodes = sorted(td["nodes"], key=lambda n: _order(n["agent_role"]))
    evidence = []
    for node in nodes:
        ev = NodeEvidence(node["node_id"], node["agent_role"])
        for _ in range(trials):
            ev.trials.append(_one_trial(td, node, original_final, corrector, test_case, agents, llm_client))
        evidence.append(ev)
    return evidence


def _one_trial(td, node, original_final, corrector, test_case, agents, llm_client) -> Trial:
    try:
        iv = corrector.correct(node, td)
    except CorrectionError as exc:
        return Trial(status=None, error=str(exc))

    base = dict(changed=iv.changed, corrected_output=iv.corrected_output,
                model_used=iv.model_used, token_usage=iv.token_usage)
    if not iv.changed:  # identity intervention: outcome is the original outcome
        oc = compare_outcome(original_final, original_final, test_case)
        return Trial(status=oc.status, final_output=original_final, **base)

    replay = replay_from(td, iv, agents=agents, llm_client=llm_client)
    oc = compare_outcome(original_final, replay.final_output, test_case)
    return Trial(status=oc.status, output_changed=bool(oc.changed_fields), replay=replay,
                 final_output=replay.final_output, **base)


# =====================================================================
# CT-2.3.5 — joint fallback (progressive repair + leave-one-out)
# =====================================================================
def _progressive_repair(td, corrector, test_case, agents, llm_client, skip: Optional[str] = None,
                        cost: Optional[JointRepair] = None):
    """Walk the pipeline correcting each node in the already-repaired world.
    Returns (repaired_roles, fixed, steps); adds the walk's cost to `cost`."""
    cur = td
    repaired, steps = [], []
    cost = cost if cost is not None else JointRepair([], False)
    for role in AGENT_SEQUENCE:
        if _is_correct(get_node(cur, "executor")["output"], test_case):
            break
        node = next((n for n in cur["nodes"] if n["agent_role"] == role), None)
        if node is None:
            continue
        if role == skip:
            steps.append({"role": role, "action": "left_uncorrected"})
            continue
        cost.n_corrections += 1
        try:
            iv = corrector.correct(node, cur)
        except CorrectionError as exc:
            steps.append({"role": role, "action": "correction_failed", "error": str(exc)})
            continue
        cost.token_usage = _add_usage(cost.token_usage, iv.token_usage)
        if not iv.changed:
            steps.append({"role": role, "action": "unchanged"})
            continue
        replay = replay_from(cur, iv, agents=agents, llm_client=llm_client)
        cost.n_replays += 1
        cost.suppressed_side_effects += len(replay.sandbox.suppressed_side_effects)
        cur = replay.trace.to_dict()
        repaired.append(role)
        # CT-4.1: the corrected output itself, so the drill-down can show a
        # joint-cause agent's correction (it changes nothing on its own)
        steps.append({"role": role, "action": "corrected", "changed_fields": iv.changed_fields,
                      "output_before": node["output"], "corrected_output": iv.corrected_output})
    fixed = _is_correct(get_node(cur, "executor")["output"], test_case)
    return repaired, fixed, steps


def repair_jointly(
    trace: TraceLike,
    corrector: Corrector,
    test_case: Mapping[str, Any],
    *,
    agents: Optional[Mapping[str, Callable[..., dict]]] = None,
    llm_client: Any = None,
) -> JointRepair:
    td = as_trace_dict(trace)
    joint = JointRepair(repaired=[], fixed=False)
    joint.repaired, joint.fixed, joint.steps = _progressive_repair(
        td, corrector, test_case, agents, llm_client, cost=joint)
    repaired, fixed = joint.repaired, joint.fixed
    if fixed and len(repaired) > 1:
        for role in repaired:
            _, still_fixed, _ = _progressive_repair(td, corrector, test_case, agents, llm_client,
                                                    skip=role, cost=joint)
            joint.leave_one_out[role] = still_fixed
        joint.necessary = [r for r in repaired if not joint.leave_one_out[r]]
    elif fixed:
        joint.necessary = list(repaired)
    return joint


# =====================================================================
# CT-2.3.2 — the formula (pure)
# =====================================================================
def compute_blame(
    evidence: list, original_correct: bool, joint: Optional[JointRepair] = None
) -> tuple[dict, str]:
    """-> ({node_id: blame}, verdict). Blame sums to 1 when attributed, else
    every node gets 0."""
    zeros = {ev.node_id: 0.0 for ev in evidence}
    if original_correct:
        return zeros, NOT_FAILED

    total = sum(ev.sufficiency for ev in evidence)
    if total > _EPS:
        return {ev.node_id: ev.sufficiency / total for ev in evidence}, ROOT_CAUSE

    if joint is not None and joint.fixed and joint.blamed:
        share = 1.0 / len(joint.blamed)
        role_of = {ev.node_id: ev.agent_role for ev in evidence}
        return {nid: (share if role in joint.blamed else 0.0) for nid, role in role_of.items()}, JOINT_CAUSE

    if any(ev.correction_failed for ev in evidence):
        return zeros, INCONCLUSIVE
    return zeros, UNATTRIBUTED


# =====================================================================
# CT-2.3.3 — blame across a full trace
# =====================================================================
@dataclass
class NodeBlame:
    node_id: str
    agent_role: str
    blame: float
    sufficiency: float
    fixes: int
    breaks: int
    trials: int
    valid_trials: int
    changed: bool
    influence: float
    correction_failed: bool
    rank: Optional[int]                     # 1 = most blamed; None when blame is 0
    corrected_output: Optional[dict]        # representative trial (-> replay_results)
    outcome_after_intervention: Optional[bool]
    model_used: Optional[str]
    replayed_final_output: Optional[dict] = None  # counterfactual final answer (representative trial)
    errors: list = field(default_factory=list)
    # CT-4.1.5: what the representative trial's replay did downstream:
    # {"reexecuted": [roles], "skipped": [roles], "outputs": {role: output}}
    # (outputs of the re-executed agents in the counterfactual run). {} when
    # the correction changed nothing (no replay ran); None when no valid trial.
    replayed_downstream: Optional[dict] = None
    # CT-3.1.7: set by classifier.tagging.tag_report on blamed nodes; None
    # until a classifier has run (the causal engine never imports Layer 3).
    predicted_failure_type: Optional[str] = None
    failure_type_confidence: Optional[float] = None
    failure_type_probabilities: Optional[dict] = None

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class BlameReport:
    run_id: Optional[str]
    test_case_name: Optional[str]
    original_correct: bool
    verdict: str
    nodes: list                       # NodeBlame, pipeline order
    root_causes: list                 # roles tied at the top blame (empty if none)
    primary_root_cause: Optional[str]
    contributors: list                # roles with blame > 0, highest first
    corrector: str
    trials_per_node: int
    joint: Optional[JointRepair] = None
    n_corrections: int = 0
    n_replays: int = 0
    token_usage: Optional[dict] = None
    suppressed_side_effects: int = 0
    evidence: list = field(default_factory=list, repr=False)
    classifier: Optional[str] = None                             # CT-3.1.7 model version, if tagged
    classifications: list = field(default_factory=list, repr=False)  # classifier.tagging.NodeClassification

    @property
    def tie(self) -> bool:
        return len(self.root_causes) > 1

    @property
    def tie_break(self) -> Optional[str]:
        return TIE_BREAK if self.tie else None

    def node(self, ref: str) -> NodeBlame:
        for n in self.nodes:
            if ref in (n.agent_role, n.node_id):
                return n
        raise KeyError(ref)

    def scores(self) -> dict:
        return {n.agent_role: n.blame for n in self.nodes}

    def percentages(self, ndigits: int = 1) -> dict:
        return {n.agent_role: round(100 * n.blame, ndigits) for n in self.nodes}

    @property
    def failure_type(self) -> Optional[str]:
        """CT-3.1.7: the predicted failure type of the primary root cause."""
        if self.primary_root_cause is None:
            return None
        return self.node(self.primary_root_cause).predicted_failure_type

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "test_case_name": self.test_case_name,
            "original_correct": self.original_correct,
            "verdict": self.verdict,
            "root_causes": self.root_causes,
            "primary_root_cause": self.primary_root_cause,
            "contributors": self.contributors,
            "tie": self.tie,
            "tie_break": self.tie_break,
            "corrector": self.corrector,
            "trials_per_node": self.trials_per_node,
            "nodes": [n.to_dict() for n in self.nodes],
            "joint": self.joint.to_dict() if self.joint else None,
            "cost": {
                "n_corrections": self.n_corrections,
                "n_replays": self.n_replays,
                "token_usage": self.token_usage,
            },
            "suppressed_side_effects": self.suppressed_side_effects,
            "classifier": self.classifier,
            "failure_type": self.failure_type,
        }


def _downstream_of(trial: Optional[Trial]) -> Optional[dict]:
    """CT-4.1.5: the counterfactual outputs of the agents a trial re-ran."""
    if trial is None:
        return None
    if trial.replay is None:  # identity correction: nothing was replayed
        return {}
    replay = trial.replay
    rerun = set(replay.reexecuted_roles)
    outputs = {
        n["agent_role"]: n["output"]
        for n in replay.trace.to_dict()["nodes"]
        if n["agent_role"] in rerun
    }
    return {
        "reexecuted": list(replay.reexecuted_roles),
        "skipped": list(replay.skipped_roles),
        "outputs": outputs,
    }


def _add_usage(total: Optional[dict], new: Optional[dict]) -> Optional[dict]:
    if not new:
        return total
    if total is None:
        return dict(new)
    return {k: total.get(k, 0) + new.get(k, 0) for k in set(total) | set(new)}


def score_trace(
    trace: TraceLike,
    corrector: Corrector,
    test_case: Mapping[str, Any],
    *,
    trials: int = 1,
    joint_fallback: bool = True,
    agents: Optional[Mapping[str, Callable[..., dict]]] = None,
    llm_client: Any = None,
) -> BlameReport:
    """Blame every node of one trace (CT-2.3.3). A malformed trace raises
    causal_engine.replay.MalformedTraceError before any correction (CT-4.5.4)."""
    td = validate_trace(as_trace_dict(trace))
    original_correct = _is_correct(get_node(td, "executor")["output"], test_case)
    evidence = intervene_each_node(td, corrector, test_case, trials=trials, agents=agents, llm_client=llm_client)

    joint = None
    if joint_fallback and not original_correct and sum(ev.sufficiency for ev in evidence) <= _EPS:
        joint = repair_jointly(td, corrector, test_case, agents=agents, llm_client=llm_client)

    blame, verdict = compute_blame(evidence, original_correct, joint)

    ranked = sorted((ev for ev in evidence if blame[ev.node_id] > _EPS),
                    key=lambda ev: (-blame[ev.node_id], _order(ev.agent_role)))
    top = blame[ranked[0].node_id] if ranked else 0.0
    root_causes = [ev.agent_role for ev in ranked if abs(blame[ev.node_id] - top) <= _EPS]
    rank_of = {ev.node_id: i + 1 for i, ev in enumerate(ranked)}

    nodes, usage, n_corr, n_replays, suppressed = [], None, 0, 0, 0
    for ev in evidence:
        rep = ev.representative()
        for t in ev.trials:
            n_corr += 1
            usage = _add_usage(usage, t.token_usage)
            if t.replay is not None:
                n_replays += 1
                suppressed += len(t.replay.sandbox.suppressed_side_effects)
        nodes.append(NodeBlame(
            node_id=ev.node_id,
            agent_role=ev.agent_role,
            blame=blame[ev.node_id],
            sufficiency=ev.sufficiency,
            fixes=ev.fixes,
            breaks=ev.breaks,
            trials=len(ev.trials),
            valid_trials=len(ev.valid),
            changed=ev.changed,
            influence=ev.influence,
            correction_failed=ev.correction_failed,
            rank=rank_of.get(ev.node_id),
            corrected_output=rep.corrected_output if rep else None,
            outcome_after_intervention=(rep.status in (FIXED, STILL_CORRECT)) if rep else None,
            model_used=rep.model_used if rep else None,
            replayed_final_output=rep.final_output if rep else None,
            errors=[t.error for t in ev.trials if t.error],
            replayed_downstream=_downstream_of(rep),
        ))

    if joint is not None:
        n_corr += joint.n_corrections
        n_replays += joint.n_replays
        usage = _add_usage(usage, joint.token_usage)
        suppressed += joint.suppressed_side_effects

    return BlameReport(
        run_id=td.get("run_id"),
        test_case_name=test_case.get("name"),
        original_correct=original_correct,
        verdict=verdict,
        nodes=nodes,
        root_causes=root_causes,
        primary_root_cause=root_causes[0] if root_causes else None,
        contributors=[ev.agent_role for ev in ranked],
        corrector=getattr(corrector, "strategy", type(corrector).__name__),
        trials_per_node=trials,
        joint=joint,
        n_corrections=n_corr,
        n_replays=n_replays,
        token_usage=usage,
        suppressed_side_effects=suppressed,
        evidence=evidence,
    )


__all__ = [
    "BlameReport", "JointRepair", "NodeBlame", "NodeEvidence", "Trial",
    "NOT_FAILED", "ROOT_CAUSE", "JOINT_CAUSE", "UNATTRIBUTED", "INCONCLUSIVE",
    "compute_blame", "repair_jointly", "score_trace", "intervene_each_node",
]
