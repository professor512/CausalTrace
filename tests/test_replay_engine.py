"""CT-2.1.1–2.1.5 — intervention interface, LLM corrector, downstream
re-execution, outcome comparison, and the single-node end-to-end flip.

Deterministic: no Postgres, no API key. The LLM corrector is exercised with
a fake google-genai-shaped client.
"""
import copy
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from causal_engine.cases import CASES, CASES_BY_NAME, run_case
from causal_engine.intervention import (
    CorrectionError,
    Corrector,
    Intervention,
    ManualCorrector,
    NodeNotFoundError,
    ReferenceCorrector,
    get_node,
    strip_injection_hooks,
)
from causal_engine.llm_corrector import LLMCorrector, build_prompt, ground_output
from causal_engine.outcome import BROKE, FIXED, STILL_CORRECT, STILL_WRONG, compare_outcome
from causal_engine.replay import ReplayError, extract_hooks, replay_from, run_intervention
from instrumentation.instrument import Trace, active_trace

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INJECTED = [c for c in CASES if c["category"] == "injected_failure"]
GOLDEN = [c for c in CASES if c["category"] == "golden"]


def _trace(name):
    trace, _, _ = run_case(CASES_BY_NAME[name])
    return trace


def _identity(node):
    return ManualCorrector(copy.deepcopy(node["output"])).correct(node)


# =====================================================================
# CT-2.1.1 — intervention interface
# =====================================================================
class TestInterventionInterface:
    def test_correctors_satisfy_protocol(self):
        assert isinstance(ReferenceCorrector(), Corrector)
        assert isinstance(ManualCorrector({}), Corrector)
        assert isinstance(LLMCorrector(llm_client=object()), Corrector)

    def test_get_node_by_role_and_id(self):
        td = _trace("golden-2").to_dict()
        node = get_node(td, "retriever")
        assert get_node(td, node["node_id"]) is node

    def test_get_node_skipped_stage_raises(self):
        # golden-1 (order status) never runs the retriever
        with pytest.raises(NodeNotFoundError):
            get_node(_trace("golden-1"), "retriever")

    def test_manual_corrector_validates_against_schema(self):
        node = get_node(_trace("golden-2"), "retriever")
        bad = dict(node["output"], policy_id="made_up_policy")
        with pytest.raises(CorrectionError, match="policy_id"):
            ManualCorrector(bad).correct(node)
        with pytest.raises(CorrectionError, match="raw_query"):
            ManualCorrector({k: v for k, v in node["output"].items() if k != "raw_query"}).correct(node)

    def test_intervention_records_provenance_and_diff(self):
        node = get_node(_trace("injected-stale-retrieval-1"), "retriever")
        iv = ReferenceCorrector().correct(node)
        assert isinstance(iv, Intervention)
        assert iv.node_id == node["node_id"] and iv.agent_role == "retriever"
        assert iv.strategy == "reference" and iv.model_used  # NOT NULL in replay_results
        assert iv.changed and "policy_id" in iv.changed_fields
        assert iv.corrected_output["policy_id"] == "electronics_14_day"
        assert "force_policy_id" in iv.notes
        json.dumps(iv.to_dict())  # persistable

    def test_reference_corrector_is_noop_on_unfaulted_nodes(self):
        for case in CASES:
            trace, _, _ = run_case(case)
            blamed = case["ground_truth_blamed_node_role"]
            for node in trace.to_dict()["nodes"]:
                iv = ReferenceCorrector().correct(node)
                assert iv.changed is (node["agent_role"] == blamed), (case["name"], node["agent_role"])

    def test_reference_corrector_does_not_record_into_enclosing_trace(self):
        node = get_node(_trace("injected-hallucinated-tool-arg-1"), "tool_caller")
        outer = Trace()
        with active_trace(outer):
            ReferenceCorrector().correct(node)
        assert outer.calls == []

    def test_corrector_does_not_mutate_node(self):
        node = get_node(_trace("injected-schema-mismatch-1"), "tool_caller")
        before = copy.deepcopy(node)
        iv = ReferenceCorrector().correct(node)
        assert node == before
        iv.corrected_output["args"]["amount"] = -1  # mutating the result can't touch the trace
        assert node == before

    def test_strip_injection_hooks(self):
        assert strip_injection_hooks({"a": 1, "force_order_id": "9", "truncate_fields": ["x"]}) == {"a": 1}


# =====================================================================
# CT-2.1.3 — downstream re-execution
# =====================================================================
class TestReplay:
    @pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
    def test_identity_intervention_reproduces_original_run(self, case):
        """Faithfulness: substituting a node's own output and replaying must
        reproduce every downstream node exactly — for every node of every case."""
        trace, run, _ = run_case(case)
        original = trace.to_dict()["nodes"]
        for node in original:
            replayed = replay_from(trace, _identity(node))
            assert replayed.final_output == run.final_output
            cf = replayed.trace.to_dict()["nodes"]
            assert [n["agent_role"] for n in cf] == [n["agent_role"] for n in original]
            for a, b in zip(cf, original, strict=True):
                assert (a["input"], a["output"]) == (b["input"], b["output"]), (case["name"], a["agent_role"])

    def test_reused_replaced_reexecuted_partition(self):
        trace = _trace("injected-stale-retrieval-1")
        r = replay_from(trace, ReferenceCorrector().correct(get_node(trace, "retriever")))
        assert r.reused_roles == ["planner"]
        assert r.reexecuted_roles == ["tool_caller", "critic", "executor"]
        assert r.skipped_roles == []

    def test_counterfactual_trace_is_new_and_original_untouched(self):
        trace = _trace("injected-stale-retrieval-1")
        before = copy.deepcopy(trace.to_dict())
        r = replay_from(trace, ReferenceCorrector().correct(get_node(trace, "retriever")))
        assert trace.to_dict() == before
        assert r.trace.run_id != trace.run_id and r.original_run_id == trace.run_id
        assert len(r.trace.edges) == len(r.trace.calls) - 1
        assert r.trace.step("retriever").output["policy_id"] == "electronics_14_day"
        assert r.trace.step("critic").input["category"] == "electronics"

    def test_works_on_a_json_round_tripped_trace_dict(self):
        """Same shape persistence.load_trace_dict() returns from Postgres."""
        case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
        td = json.loads(json.dumps(_trace(case["name"]).to_dict()))
        result = run_intervention(td, "tool_caller", ReferenceCorrector(), case)
        assert result.fixed

    def test_downstream_injection_hooks_are_preserved(self):
        """Only the intervened node is fixed: the critic's truncation must survive
        an intervention on the (innocent) tool_caller."""
        case = CASES_BY_NAME["injected-context-truncation-1"]
        trace = _trace(case["name"])
        assert extract_hooks(trace.to_dict())["critic"] == {"truncate_fields": ["order_date", "status"]}
        result = run_intervention(trace, "tool_caller", ReferenceCorrector(), case)
        assert result.replay.trace.step("critic").input["truncate_fields"] == ["order_date", "status"]
        assert result.outcome.status == STILL_WRONG

    def test_corrected_planner_can_enable_a_skipped_stage(self):
        """golden-1 skips the retriever; a planner correction that asks for a
        policy lookup must make the replay run it."""
        trace = _trace("golden-1")
        planner = get_node(trace, "planner")
        iv = ManualCorrector(dict(planner["output"], needs_policy_lookup=True)).correct(planner)
        r = replay_from(trace, iv)
        assert "retriever" in r.reexecuted_roles
        assert r.trace.step("retriever") is not None

    def test_corrected_planner_can_skip_a_stage(self):
        trace = _trace("golden-2")
        planner = get_node(trace, "planner")
        iv = ManualCorrector(dict(planner["output"], needs_order_lookup=False)).correct(planner)
        r = replay_from(trace, iv)
        assert "tool_caller" in r.skipped_roles
        assert r.trace.step("tool_caller") is None
        assert r.final_output["response_text"] != "Yes, eligible for return"  # no order date -> not eligible

    def test_custom_agent_registry_is_used_downstream(self):
        """The CT-2.2.2 swap point: replay must call the registry's tool_caller."""
        from causal_engine.intervention import default_agent_registry

        calls = []
        agents = default_agent_registry()
        real = agents["tool_caller"]
        agents["tool_caller"] = lambda inp: calls.append(inp) or real(inp)
        trace = _trace("golden-2")
        replay_from(trace, _identity(get_node(trace, "planner")), agents=agents)
        assert len(calls) == 1

    def test_rejects_foreign_or_mislabelled_intervention(self):
        trace = _trace("golden-2")
        node = get_node(trace, "retriever")
        iv = _identity(node)
        with pytest.raises(NodeNotFoundError):
            replay_from(_trace("golden-2"), iv)  # node_id from a different run
        bad = Intervention(node["node_id"], "critic", node["output"], node["output"], "manual", "manual")
        with pytest.raises(ReplayError):
            replay_from(trace, bad)


# =====================================================================
# CT-2.1.4 — outcome comparison
# =====================================================================
class TestOutcome:
    CASE = {"correctness_check_type": "exact_match",
            "correctness_check_spec": {"expected_value": "Yes, eligible for return"}}
    RIGHT = {"response_text": "Yes, eligible for return"}
    WRONG = {"response_text": "No, outside the return window"}

    @pytest.mark.parametrize("orig,after,status,delta", [
        ("WRONG", "RIGHT", FIXED, 1), ("WRONG", "WRONG", STILL_WRONG, 0),
        ("RIGHT", "RIGHT", STILL_CORRECT, 0), ("RIGHT", "WRONG", BROKE, -1),
    ])
    def test_all_four_transitions(self, orig, after, status, delta):
        oc = compare_outcome(getattr(self, orig), getattr(self, after), self.CASE)
        assert (oc.status, oc.delta, oc.fixed) == (status, delta, status == FIXED)

    def test_changed_fields(self):
        assert compare_outcome(self.WRONG, self.RIGHT, self.CASE).changed_fields == ["response_text"]
        assert compare_outcome(self.WRONG, self.WRONG, self.CASE).changed_fields == []

    def test_test_case_without_check_raises(self):
        with pytest.raises(ValueError):
            compare_outcome(self.WRONG, self.RIGHT, {"name": "x"})

    @pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
    def test_uses_the_same_check_that_judged_the_original(self, case):
        _, run, ok = run_case(case)
        assert compare_outcome(run.final_output, run.final_output, case).original_correct is ok


# =====================================================================
# CT-2.1.5 — end-to-end: single-node substitution flips a known-bad trace
# =====================================================================
@pytest.mark.parametrize("case", INJECTED, ids=[c["name"] for c in INJECTED])
def test_correcting_the_root_cause_flips_outcome_to_correct(case):
    trace, _, ok = run_case(case)
    assert ok is False
    result = run_intervention(trace, case["ground_truth_blamed_node_role"], ReferenceCorrector(), case)
    assert result.outcome.status == FIXED


@pytest.mark.parametrize("case", INJECTED, ids=[c["name"] for c in INJECTED])
def test_correcting_any_other_node_does_not_flip(case):
    trace, _, _ = run_case(case)
    for node in trace.to_dict()["nodes"]:
        if node["agent_role"] == case["ground_truth_blamed_node_role"]:
            continue
        result = run_intervention(trace, node["node_id"], ReferenceCorrector(), case)
        assert result.outcome.status == STILL_WRONG, (case["name"], node["agent_role"])


@pytest.mark.parametrize("case", GOLDEN, ids=[c["name"] for c in GOLDEN])
def test_golden_runs_never_break_under_reference_correction(case):
    trace, _, _ = run_case(case)
    for node in trace.to_dict()["nodes"]:
        assert run_intervention(trace, node["node_id"], ReferenceCorrector(), case).outcome.status == STILL_CORRECT


@pytest.mark.parametrize("case", INJECTED, ids=[c["name"] for c in INJECTED])
def test_manual_script_flips_each_injected_case(case):
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "replay_single_node.py"),
         "--case", case["name"], "--node", case["ground_truth_blamed_node_role"], "--expect", "fixed"],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "FIXED" in proc.stdout


# =====================================================================
# CT-2.1.2 — LLM corrector (fake client)
# =====================================================================
class FakeLLM:
    """google-genai-shaped: client.models.generate_content(...) -> .text/.usage_metadata"""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []
        self.models = self

    def generate_content(self, *, model, contents, config=None):
        self.prompts.append(contents)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=20, total_token_count=120)
        return SimpleNamespace(text=text, usage_metadata=usage)


class TestLLMCorrector:
    def _tool_node(self):
        return get_node(_trace("injected-hallucinated-tool-arg-1"), "tool_caller")

    def test_valid_reply_becomes_an_intervention(self):
        node = self._tool_node()
        llm = FakeLLM({"tool_name": "get_order_status", "args": {"order_id": "1042"},
                       "result": None, "error": None, "raw_query": "x"})
        iv = LLMCorrector(llm, model="fake-model").correct(node)
        assert iv.strategy == "llm" and iv.model_used == "fake-model" and iv.attempts == 1
        assert iv.corrected_output["args"] == {"order_id": "1042"}
        assert iv.token_usage == {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}

    def test_tool_result_is_grounded_by_executing_the_mock_tool(self):
        node = self._tool_node()
        llm = FakeLLM({"tool_name": "get_order_status", "args": {"order_id": "1042"},
                       "result": {"order_id": "1042", "status": "teleported"}, "error": None,
                       "raw_query": "invented"})
        out = LLMCorrector(llm).correct(node).corrected_output
        assert out["result"]["status"] == "delivered"  # from the fixture, not the LLM
        assert out["raw_query"] == node["input"]["raw_query"]

    def test_retriever_text_is_grounded_from_corpus(self):
        node = get_node(_trace("injected-stale-retrieval-1"), "retriever")
        out = ground_output("retriever", {"policy_id": "electronics_14_day", "policy_text": "anything"},
                            node["input"])
        assert out["category"] == "electronics" and "14 days" in out["policy_text"]
        with pytest.raises(CorrectionError, match="unknown policy_id"):
            ground_output("retriever", {"policy_id": "nope"}, node["input"])

    def test_retries_with_error_feedback_then_succeeds(self):
        node = get_node(_trace("injected-stale-retrieval-1"), "retriever")
        llm = FakeLLM("not json at all", {"policy_id": "bogus"}, "```json\n{\"policy_id\": \"electronics_14_day\"}\n```")
        iv = LLMCorrector(llm).correct(node)
        assert iv.attempts == 3 and iv.corrected_output["policy_id"] == "electronics_14_day"
        assert "previous answer was rejected" in llm.prompts[1]
        assert "unknown policy_id" in llm.prompts[2]
        assert iv.token_usage["total_tokens"] == 360

    def test_gives_up_after_max_attempts(self):
        node = self._tool_node()
        llm = FakeLLM(RuntimeError("503"), "[]")
        with pytest.raises(CorrectionError, match="after 2 attempt"):
            LLMCorrector(llm, max_attempts=2).correct(node)

    def test_schema_violation_is_rejected(self):
        node = get_node(_trace("injected-context-truncation-1"), "critic")
        bad = dict(node["output"], decision="maybe")
        with pytest.raises(CorrectionError, match="decision"):
            LLMCorrector(FakeLLM(bad), max_attempts=1).correct(node)

    def test_prompt_hides_injection_hooks_and_the_expected_answer(self):
        case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
        prompt = build_prompt(self._tool_node())
        assert "force_order_id" not in prompt
        assert "expected_value" not in prompt and "correctness" not in prompt
        assert '"order_id": "1042"' in prompt  # the planner's (correct) id is visible
        assert "tool_caller" in prompt and '"additionalProperties"' in prompt
        prompt = build_prompt(get_node(_trace("injected-context-truncation-1"), "critic"))
        assert "truncate_fields" not in prompt and "2026-08-16" in prompt
        assert case["query"] in build_prompt(self._tool_node())

    def test_llm_corrector_end_to_end_flips_the_hallucinated_tool_arg_case(self):
        case = CASES_BY_NAME["injected-hallucinated-tool-arg-1"]
        trace, _, _ = run_case(case)
        llm = FakeLLM({"tool_name": "get_order_status", "args": {"order_id": "1042"},
                       "result": None, "error": None, "raw_query": ""})
        result = run_intervention(trace, "tool_caller", LLMCorrector(llm), case)
        assert result.outcome.status == FIXED
        assert result.replay.trace.step("tool_caller").model_used == result.intervention.model_used

    def test_missing_client_raises(self):
        with pytest.raises(CorrectionError):
            LLMCorrector(None).correct(self._tool_node())
