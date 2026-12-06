"""CT-2.3.1–2.3.5 — blame scoring across every node of a trace.

Deterministic: no Postgres, no API key. Stochastic correctors are simulated
with scripted correctors; the LLM path uses a fake google-genai client.
"""
import copy
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from causal_engine.blame import (
    INCONCLUSIVE,
    JOINT_CAUSE,
    NOT_FAILED,
    ROOT_CAUSE,
    UNATTRIBUTED,
    JointRepair,
    NodeEvidence,
    Trial,
    compute_blame,
    intervene_each_node,
    repair_jointly,
    score_trace,
)
from causal_engine.cases import CASES, CASES_BY_NAME, MULTI_FAULT_CASES, run_case
from causal_engine.intervention import (
    CorrectionError,
    ManualCorrector,
    ReferenceCorrector,
    get_node,
)
from causal_engine.llm_corrector import LLMCorrector
from causal_engine.outcome import BROKE, FIXED, STILL_CORRECT, STILL_WRONG
from tool_safety import live_execution_counts

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INJECTED = [c for c in CASES if c["category"] == "injected_failure"]
GOLDEN = [c for c in CASES if c["category"] == "golden"]
MULTI = MULTI_FAULT_CASES[0]


def _trace(case):
    return run_case(case)[0]


# ---------------------------------------------------------------------
# Scripted correctors (stand-ins for a stochastic LLM corrector)
# ---------------------------------------------------------------------
class ScriptedCorrector:
    """Reference corrector, except for roles in `scripts`. A script maps a
    role to a list of behaviours cycled per call: "reference", "identity",
    "fail", or a callable(node) -> corrected output."""

    strategy = "scripted"

    def __init__(self, **scripts):
        self.scripts = scripts
        self.calls = {}
        self.reference = ReferenceCorrector()

    def correct(self, node, trace=None):
        role = node["agent_role"]
        plan = self.scripts.get(role, ["reference"])
        i = self.calls.get(role, 0)
        self.calls[role] = i + 1
        step = plan[i % len(plan)]
        if step == "reference":
            return self.reference.correct(node, trace)
        if step == "identity":
            return ManualCorrector(copy.deepcopy(node["output"])).correct(node)
        if step == "fail":
            raise CorrectionError("scripted failure")
        return ManualCorrector(step(node)).correct(node)


def compensate_not_eligible(node):
    """A critic 'correction' that compensates for a bad upstream policy."""
    return dict(node["output"], decision="not_eligible")


def break_eligible(node):
    return dict(node["output"], decision="not_eligible")


# =====================================================================
# CT-2.3.1 — every node, one at a time
# =====================================================================
class TestEveryNodeLoop:
    def test_one_evidence_per_recorded_node_in_pipeline_order(self):
        trace = _trace(CASES_BY_NAME["injected-stale-retrieval-1"])
        ev = intervene_each_node(trace, ReferenceCorrector(), CASES_BY_NAME["injected-stale-retrieval-1"])
        assert [e.agent_role for e in ev] == ["planner", "retriever", "tool_caller", "critic", "executor"]
        assert [e.node_id for e in ev] == [n["node_id"] for n in trace.to_dict()["nodes"]]

    def test_skipped_stages_are_not_tested(self):
        case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]  # order status: no retriever
        ev = intervene_each_node(_trace(case), ReferenceCorrector(), case)
        assert "retriever" not in [e.agent_role for e in ev]

    def test_identity_corrections_skip_the_replay(self):
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        ev = intervene_each_node(_trace(case), ReferenceCorrector(), case)
        for e in ev:
            (t,) = e.trials
            assert (t.replay is not None) is (e.agent_role == "retriever")
            assert t.status == (FIXED if e.agent_role == "retriever" else STILL_WRONG)

    def test_trials_per_node(self):
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        ev = intervene_each_node(_trace(case), ReferenceCorrector(), case, trials=3)
        assert all(len(e.trials) == 3 for e in ev)
        with pytest.raises(ValueError):
            intervene_each_node(_trace(case), ReferenceCorrector(), case, trials=0)

    def test_correction_errors_are_recorded_not_raised(self):
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        ev = intervene_each_node(_trace(case), ScriptedCorrector(critic=["fail"]), case)
        critic = next(e for e in ev if e.agent_role == "critic")
        assert critic.correction_failed and critic.trials[0].error == "scripted failure"


# =====================================================================
# CT-2.3.2 — the formula (pure, synthetic evidence)
# =====================================================================
def _ev(nid, role, statuses):
    return NodeEvidence(nid, role, [Trial(status=s, error="x" if s is None else None) for s in statuses])


class TestFormula:
    def test_blame_is_sufficiency_normalised_to_one(self):
        ev = [_ev("a", "retriever", [FIXED] * 4 + [STILL_WRONG]),
              _ev("b", "critic", [FIXED] + [STILL_WRONG] * 4),
              _ev("c", "executor", [STILL_WRONG] * 5)]
        blame, verdict = compute_blame(ev, original_correct=False)
        assert verdict == ROOT_CAUSE
        assert blame == pytest.approx({"a": 0.8, "b": 0.2, "c": 0.0})
        assert sum(blame.values()) == pytest.approx(1.0)

    def test_correct_run_gets_no_blame_even_if_corrections_break_it(self):
        ev = [_ev("a", "critic", [BROKE]), _ev("b", "executor", [STILL_CORRECT])]
        assert compute_blame(ev, original_correct=True) == ({"a": 0.0, "b": 0.0}, NOT_FAILED)

    def test_failed_trials_are_excluded_from_the_denominator(self):
        ev = [_ev("a", "retriever", [FIXED, None, None]), _ev("b", "critic", [STILL_WRONG])]
        blame, _ = compute_blame(ev, False)
        assert ev[0].sufficiency == 1.0 and blame["a"] == 1.0

    def test_joint_blame_split_over_necessary_members(self):
        ev = [_ev("a", "retriever", [STILL_WRONG]), _ev("b", "critic", [STILL_WRONG]),
              _ev("c", "executor", [STILL_WRONG])]
        joint = JointRepair(repaired=["retriever", "critic"], fixed=True, necessary=["retriever", "critic"])
        assert compute_blame(ev, False, joint) == ({"a": 0.5, "b": 0.5, "c": 0.0}, JOINT_CAUSE)

    def test_redundant_joint_repair_splits_over_the_repaired_set(self):
        ev = [_ev("a", "retriever", [STILL_WRONG]), _ev("b", "critic", [STILL_WRONG])]
        joint = JointRepair(repaired=["retriever", "critic"], fixed=True, necessary=[])
        assert compute_blame(ev, False, joint)[0] == {"a": 0.5, "b": 0.5}

    def test_unattributed_and_inconclusive(self):
        ev = [_ev("a", "retriever", [STILL_WRONG]), _ev("b", "critic", [STILL_WRONG])]
        assert compute_blame(ev, False, JointRepair([], False))[1] == UNATTRIBUTED
        ev.append(_ev("c", "executor", [None]))
        assert compute_blame(ev, False, JointRepair([], False)) == ({"a": 0, "b": 0, "c": 0}, INCONCLUSIVE)


# =====================================================================
# CT-2.3.3 / 2.3.4 — full traces vs hand-labelled ground truth
# =====================================================================
@pytest.mark.parametrize("case", INJECTED, ids=[c["name"] for c in INJECTED])
def test_injected_failure_node_gets_the_highest_blame(case):
    report = score_trace(_trace(case), ReferenceCorrector(), case)
    truth = case["ground_truth_blamed_node_role"]
    assert report.verdict == ROOT_CAUSE
    assert report.primary_root_cause == truth and report.root_causes == [truth]
    assert report.node(truth).blame == 1.0 and report.node(truth).rank == 1
    assert all(n.blame == 0.0 and n.rank is None for n in report.nodes if n.agent_role != truth)
    assert report.percentages()[truth] == 100.0


@pytest.mark.parametrize("case", GOLDEN, ids=[c["name"] for c in GOLDEN])
def test_golden_runs_get_no_blame(case):
    report = score_trace(_trace(case), ReferenceCorrector(), case)
    assert report.verdict == NOT_FAILED and report.original_correct
    assert report.root_causes == [] and report.primary_root_cause is None
    assert all(n.blame == 0.0 and n.breaks == 0 for n in report.nodes)
    assert report.joint is None


def test_report_shape_and_persistence_fields():
    case = CASES_BY_NAME["injected-stale-retrieval-1"]
    trace = _trace(case)
    report = score_trace(trace, ReferenceCorrector(), case)
    d = json.loads(json.dumps(report.to_dict(), default=str))
    assert d["run_id"] == trace.run_id and d["test_case_name"] == case["name"]
    assert d["cost"] == {"n_corrections": 5, "n_replays": 1, "token_usage": None}
    retr = report.node("retriever")
    # what CT-2.4.2 writes to replay_results
    assert retr.corrected_output["policy_id"] == "electronics_14_day"
    assert retr.outcome_after_intervention is True and retr.model_used == "reference:clean_rerun"
    assert report.node("critic").outcome_after_intervention is False
    assert report.node(retr.node_id) is retr
    assert sum(report.scores().values()) == pytest.approx(1.0)


def test_works_on_a_json_round_tripped_trace_dict():
    case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
    td = json.loads(json.dumps(_trace(case).to_dict()))
    assert score_trace(td, ReferenceCorrector(), case).primary_root_cause == "tool_caller"


def test_scoring_never_executes_a_live_tool():
    """Every trial replays through CT-2.2's sandbox (refund cases included)."""
    traces = [(c, _trace(c)) for c in CASES]
    before = live_execution_counts()
    for case, trace in traces:
        score_trace(trace, ReferenceCorrector(), case)
    assert live_execution_counts() == before


def test_suppressed_side_effects_are_counted():
    """A planner 'correction' on the refund run makes the replay re-run the
    tool_caller: the refund is answered by the sandbox and counted."""
    case = CASES_BY_NAME["golden-5"]
    extra_lookup = ScriptedCorrector(planner=[lambda n: dict(n["output"], needs_policy_lookup=True)])
    trace = _trace(case)  # the original (production) run may act; analysis may not
    before = live_execution_counts()
    report = score_trace(trace, extra_lookup, case)
    assert report.suppressed_side_effects == 1 and report.n_replays == 1
    assert report.verdict == NOT_FAILED
    assert live_execution_counts() == before


# =====================================================================
# CT-2.3.5 — edge cases
# =====================================================================
class TestEdgeCases:
    def test_multiple_contributing_nodes_joint_fallback(self):
        """Two faults that mask each other: no single fix works, both are
        necessary, blame splits 50/50."""
        report = score_trace(_trace(MULTI), ReferenceCorrector(), MULTI)
        assert report.verdict == JOINT_CAUSE
        assert report.percentages() == {"planner": 0.0, "retriever": 50.0, "tool_caller": 0.0,
                                        "critic": 50.0, "executor": 0.0}
        assert report.root_causes == MULTI["ground_truth_blamed_roles"]
        assert report.tie and report.primary_root_cause == "retriever" and report.tie_break == "upstream_first"
        j = report.joint
        assert j.repaired == ["retriever", "critic"] and j.fixed
        assert j.leave_one_out == {"retriever": False, "critic": False}
        # the critic's fault was invisible to single-node testing (masked upstream)
        assert report.node("critic").changed is False

    def test_joint_fallback_can_be_disabled(self):
        report = score_trace(_trace(MULTI), ReferenceCorrector(), MULTI, joint_fallback=False)
        assert report.verdict == UNATTRIBUTED and report.joint is None

    def test_no_node_fixes_the_outcome(self):
        """A corrector that finds nothing to fix anywhere."""
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        everything_identity = ScriptedCorrector(**{r: ["identity"] for r in
                                                   ("planner", "retriever", "tool_caller", "critic", "executor")})
        report = score_trace(_trace(case), everything_identity, case)
        assert report.verdict == UNATTRIBUTED
        assert report.root_causes == [] and all(n.blame == 0 for n in report.nodes)
        assert report.joint.repaired == [] and not report.joint.fixed

    def test_tie_between_root_cause_and_compensating_node(self):
        """Fixing the retriever or 'fixing' the critic both flip the answer:
        tied, both reported, upstream node is primary."""
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        report = score_trace(_trace(case), ScriptedCorrector(critic=[compensate_not_eligible]), case)
        assert report.verdict == ROOT_CAUSE and report.tie
        assert report.root_causes == ["retriever", "critic"]
        assert report.primary_root_cause == "retriever"
        assert report.node("retriever").blame == report.node("critic").blame == 0.5
        assert report.node("retriever").rank == 1 and report.node("critic").rank == 2

    def test_graded_blame_from_a_stochastic_corrector(self):
        """Retriever fixed in 4/5 trials, critic compensates in 1/5 -> 80/20."""
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        flaky = ScriptedCorrector(
            retriever=["reference"] * 4 + ["identity"],
            critic=["identity"] * 4 + [compensate_not_eligible],
        )
        report = score_trace(_trace(case), flaky, case, trials=5)
        assert report.percentages()["retriever"] == 80.0 and report.percentages()["critic"] == 20.0
        assert report.node("retriever").sufficiency == 0.8 and report.node("critic").sufficiency == 0.2
        assert report.primary_root_cause == "retriever" and not report.tie
        assert report.contributors == ["retriever", "critic"]
        assert report.n_corrections == 25 and report.n_replays == 5

    def test_corrector_fails_everywhere_is_inconclusive(self):
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        fail_all = ScriptedCorrector(**{r: ["fail"] for r in
                                        ("planner", "retriever", "tool_caller", "critic", "executor")})
        report = score_trace(_trace(case), fail_all, case)
        assert report.verdict == INCONCLUSIVE
        assert all(n.correction_failed and n.errors for n in report.nodes)
        assert all(n.corrected_output is None and n.outcome_after_intervention is None for n in report.nodes)

    def test_failure_on_an_innocent_node_does_not_block_attribution(self):
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        report = score_trace(_trace(case), ScriptedCorrector(executor=["fail"]), case)
        assert report.verdict == ROOT_CAUSE and report.primary_root_cause == "retriever"
        assert report.node("executor").correction_failed

    def test_harmful_correction_on_a_golden_run_is_reported_not_blamed(self):
        case = CASES_BY_NAME["golden-2"]
        report = score_trace(_trace(case), ScriptedCorrector(critic=[break_eligible]), case)
        assert report.verdict == NOT_FAILED
        assert report.node("critic").breaks == 1 and report.node("critic").blame == 0.0

    def test_repair_jointly_directly(self):
        joint = repair_jointly(_trace(MULTI), ReferenceCorrector(), MULTI)
        assert [s["action"] for s in joint.steps] == ["unchanged", "corrected", "unchanged", "corrected"]
        assert joint.blamed == ["retriever", "critic"]


# ---------------------------------------------------------------------
# LLM corrector path (fake client) + token accounting
# ---------------------------------------------------------------------
class FakeLLM:
    """Echoes a tool_caller fix; returns every other node unchanged."""

    def __init__(self):
        self.models = self

    def generate_content(self, *, model, contents, config=None):
        marker = "Agent's original output (JSON):\n"
        original = json.loads(contents.split(marker, 1)[1].split("\n\nThe output MUST", 1)[0])
        if "You are examining ONE agent: the tool_caller" in contents:
            original = dict(original, args={"order_id": "1042"}, tool_name="get_order_status")
        usage = SimpleNamespace(prompt_token_count=10, candidates_token_count=5, total_token_count=15)
        return SimpleNamespace(text=json.dumps(original), usage_metadata=usage)


def test_llm_corrector_blame_end_to_end():
    case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
    report = score_trace(_trace(case), LLMCorrector(FakeLLM(), model="fake-model"), case)
    assert report.corrector == "llm" and report.verdict == ROOT_CAUSE
    assert report.primary_root_cause == "tool_caller" and report.node("tool_caller").blame == 1.0
    assert report.node("tool_caller").model_used == "fake-model"
    assert report.token_usage["total_tokens"] == 15 * len(report.nodes)


# ---------------------------------------------------------------------
# Validation script (CT-2.3.4)
# ---------------------------------------------------------------------
def test_validation_script_passes_on_all_cases():
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "validate_blame.py")],
                          capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "4/4 injected cases" in proc.stdout and "PASS" in proc.stdout


# ---------------------------------------------------------------------
# LLM corrector: provider rate limits (429) are waited out, not failures
# ---------------------------------------------------------------------
class RateLimitedLLM(FakeLLM):
    """Fails the first `n` calls with a Gemini-shaped 429, then behaves."""

    def __init__(self, n):
        super().__init__()
        self.n, self.calls = n, 0

    def generate_content(self, **kw):
        self.calls += 1
        if self.calls <= self.n:
            raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 43.09s. 'retryDelay': '43s'")
        return super().generate_content(**kw)


def test_rate_limits_are_waited_out_without_using_attempts():
    from causal_engine.llm_corrector import rate_limit_delay

    assert rate_limit_delay(RuntimeError("429 RESOURCE_EXHAUSTED ... retry in 43.09s")) == 43.09
    assert rate_limit_delay(RuntimeError("RESOURCE_EXHAUSTED 'retryDelay': '12s'")) == 12.0
    assert rate_limit_delay(RuntimeError("503 UNAVAILABLE")) is None

    slept = []
    case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
    node = get_node(_trace(case), "tool_caller")
    corrector = LLMCorrector(RateLimitedLLM(4), max_attempts=1, sleep=slept.append)
    iv = corrector.correct(node)
    assert iv.attempts == 1 and iv.corrected_output["args"] == {"order_id": "1042"}
    assert slept == [44.09] * 4 and corrector.rate_limit_waits == 4


def test_rate_limit_waits_are_capped():
    case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
    node = get_node(_trace(case), "tool_caller")
    corrector = LLMCorrector(RateLimitedLLM(100), max_attempts=2, max_rate_limit_waits=3,
                             sleep=lambda s: None)
    with pytest.raises(CorrectionError, match="after 2 attempt"):
        corrector.correct(node)
    assert corrector.rate_limit_waits == 3


def test_min_interval_paces_calls():
    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(round(s, 3))
        now[0] += s

    case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
    corrector = LLMCorrector(FakeLLM(), min_interval_s=4.0, sleep=sleep, clock=lambda: now[0])
    report = score_trace(_trace(case), corrector, case)
    assert report.primary_root_cause == "tool_caller"
    assert slept == [4.0] * (len(report.nodes) - 1)  # every call after the first waits


def test_joint_fallback_cost_is_counted_in_the_report():
    """CT-2.5.2: the fallback's own corrections/replays belong in the cost
    totals (CT-4.3.4 benchmarks them). Full walk: 4 corrections, 2 replays;
    leave-out-retriever: 4, 0; leave-out-critic: 4, 1."""
    report = score_trace(_trace(MULTI), ReferenceCorrector(), MULTI)
    j = report.joint
    assert (j.n_corrections, j.n_replays) == (12, 3)
    assert (report.n_corrections, report.n_replays) == (5 + 12, 1 + 3)
    assert report.to_dict()["joint"]["cost"]["n_replays"] == 3
