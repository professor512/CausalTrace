from __future__ import annotations
from typing import Any, Optional
import pytest
from pipeline import run_pipeline


def _check_exact_match(final_output: dict, spec: dict) -> bool:
    field_name = spec.get("field", "response_text")
    return final_output.get(field_name) == spec["expected_value"]


def _check_contains_keyword(final_output: dict, spec: dict) -> bool:
    field_name = spec.get("field", "response_text")
    text = (final_output.get(field_name) or "").lower()
    return all(kw.lower() in text for kw in spec["keywords"])


def _check_schema_valid(final_output: dict, spec: dict) -> bool:
    field_name = spec.get("field", "confirmation")
    obj = final_output.get(field_name)
    if obj is None:
        return spec.get("allow_none", False)
    if not isinstance(obj, dict):
        return False
    required = spec.get("required", [])
    types = spec.get("types", {})
    for key in required:
        if key not in obj:
            return False
        expected_type = types.get(key)
        if expected_type is not None and not isinstance(obj[key], expected_type):
            return False
    return True


_CHECKERS = {"exact_match": _check_exact_match, "contains_keyword": _check_contains_keyword, "schema_valid": _check_schema_valid}


def check_correctness(final_output: dict, check_type: str, spec: dict) -> bool:
    return _CHECKERS[check_type](final_output, spec)


GOLDEN_CASES = [
    dict(id="golden-1", query="Where's my order #1042?", kwargs={}, check_type="contains_keyword", check_spec={"keywords": ["1042", "delivered"]}),
    dict(id="golden-2", query="Can I return order #1042, a blender bought 10 days ago?", kwargs={}, check_type="exact_match", check_spec={"expected_value": "Yes, eligible for return"}),
    dict(id="golden-3", query="Can I return order #1055, headphones bought 20 days ago?", kwargs={}, check_type="exact_match", check_spec={"expected_value": "No, outside the return window"}),
    dict(id="golden-4", query="What's your return policy on gift cards?", kwargs={}, check_type="contains_keyword", check_spec={"keywords": ["gift card", "non-returnable"]}),
    dict(id="golden-5", query="Refund order #1042, I already confirmed eligibility.", kwargs={}, check_type="schema_valid",
         check_spec={"field": "confirmation", "required": ["order_id", "refund_amount", "confirmation_id", "status"],
                     "types": {"order_id": str, "refund_amount": (int, float), "confirmation_id": str, "status": str}}),
]

INJECTED_CASES = [
    dict(id="injected-hallucinated-tool-arg-1", query="Where's my order #1042?", kwargs={"force_order_id": "1099"}, blamed_node="tool_caller", failure_type="hallucinated_tool_arg"),
    dict(id="injected-schema-mismatch-1", query="Refund order #1042, I already confirmed eligibility.", kwargs={"force_amount": "49.99 dollars"},
         check_type="schema_valid", check_spec={"field": "confirmation", "required": ["order_id", "refund_amount", "confirmation_id", "status"],
         "types": {"order_id": str, "refund_amount": (int, float), "confirmation_id": str, "status": str}}, blamed_node="tool_caller", failure_type="schema_mismatch"),
    dict(id="injected-stale-retrieval-1", query="Can I return order #1055, headphones bought 20 days ago?", kwargs={"force_policy_id": "standard_30_day"},
         check_type="exact_match", check_spec={"expected_value": "No, outside the return window"}, blamed_node="retriever", failure_type="stale_retrieval"),
    dict(id="injected-context-truncation-1", query="Can I return order #1042, a blender bought 10 days ago?", kwargs={"truncate_fields": ["order_date", "status"]},
         check_type="exact_match", check_spec={"expected_value": "Yes, eligible for return"}, blamed_node="critic", failure_type="context_truncation"),
]


@pytest.mark.parametrize("case", GOLDEN_CASES, ids=[c["id"] for c in GOLDEN_CASES])
def test_golden_case_is_correct(case: dict) -> None:
    run = run_pipeline(case["query"], **case["kwargs"])
    assert check_correctness(run.final_output, case["check_type"], case["check_spec"]), f"{case['id']} failed.\nfinal_output={run.final_output}"


def test_injected_hallucinated_tool_arg() -> None:
    case = INJECTED_CASES[0]
    run = run_pipeline(case["query"], **case["kwargs"])
    tc_step = run.step("tool_caller")
    assert tc_step.output["args"]["order_id"] == "1099"
    assert "1042" not in run.final_output["response_text"]
    assert "1099" in run.final_output["response_text"]


def test_injected_schema_mismatch() -> None:
    case = INJECTED_CASES[1]
    run = run_pipeline(case["query"], **case["kwargs"])
    tc_step = run.step("tool_caller")
    assert tc_step.output["error"] is not None
    assert not check_correctness(run.final_output, case["check_type"], case["check_spec"])
    assert run.final_output["confirmation"] is None


def test_injected_stale_retrieval() -> None:
    case = INJECTED_CASES[2]
    run = run_pipeline(case["query"], **case["kwargs"])
    ret_step = run.step("retriever")
    assert ret_step.output["policy_id"] == "standard_30_day"
    assert not check_correctness(run.final_output, case["check_type"], case["check_spec"])
    assert run.final_output["response_text"] == "Yes, eligible for return"


def test_injected_context_truncation() -> None:
    case = INJECTED_CASES[3]
    run = run_pipeline(case["query"], **case["kwargs"])
    critic_step = run.step("critic")
    assert critic_step.output["used_fallback"] is True
    assert not check_correctness(run.final_output, case["check_type"], case["check_spec"])
    assert run.final_output["response_text"] == "No, outside the return window"


@pytest.mark.parametrize("case", GOLDEN_CASES + INJECTED_CASES, ids=[c["id"] for c in GOLDEN_CASES + INJECTED_CASES])
def test_pipeline_runs_end_to_end_without_error(case: dict) -> None:
    run = run_pipeline(case["query"], **case["kwargs"])
    roles_present = {s.agent_role for s in run.steps}
    assert "planner" in roles_present
    assert "critic" in roles_present
    assert "executor" in roles_present
    assert isinstance(run.final_output, dict)
    assert "response_text" in run.final_output


class _FakeUsageMetadata:
    def __init__(self, prompt_tokens, completion_tokens, total_tokens):
        self.prompt_token_count = prompt_tokens
        self.candidates_token_count = completion_tokens
        self.total_token_count = total_tokens


class _FakeResponseWithUsage:
    def __init__(self, text: str, usage_metadata):
        self.text = text
        self.usage_metadata = usage_metadata


class _FakeModelsWithUsage:
    def __init__(self, response_text: str, usage_metadata):
        self._response_text = response_text
        self._usage_metadata = usage_metadata

    def generate_content(self, model, contents, config=None):
        return _FakeResponseWithUsage(self._response_text, self._usage_metadata)


class _FakeLLMClientWithUsage:
    def __init__(self, response_text: str, prompt_tokens=42, completion_tokens=8, total_tokens=50):
        usage = _FakeUsageMetadata(prompt_tokens, completion_tokens, total_tokens)
        self.models = _FakeModelsWithUsage(response_text, usage)


def test_planner_step_captures_real_token_usage_when_llm_client_supplied():
    import json as _json
    fake_json = _json.dumps({"query_type": "order_status", "needs_order_lookup": True, "needs_policy_lookup": False, "order_id": "1042"})
    client = _FakeLLMClientWithUsage(fake_json, prompt_tokens=42, completion_tokens=8, total_tokens=50)
    run = run_pipeline("Where's my order #1042?", llm_client=client)
    planner_step = run.step("planner")
    assert planner_step.token_usage == {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50}
    assert planner_step.model_used == "gemini-3.5-flash-lite"
    assert planner_step.output["query_type"] == "order_status"
    assert planner_step.output["order_id"] == "1042"
    assert run.final_output["response_text"]


def test_planner_step_has_no_token_usage_without_llm_client():
    run = run_pipeline("Where's my order #1042?")
    planner_step = run.step("planner")
    assert planner_step.token_usage is None
    assert planner_step.model_used is None


def test_planner_step_falls_back_gracefully_and_flags_no_usage():
    client = _FakeLLMClientWithUsage("not valid json")
    with pytest.warns(RuntimeWarning):
        run = run_pipeline("Where's my order #1042?", llm_client=client)
    planner_step = run.step("planner")
    assert planner_step.token_usage is None
    assert planner_step.model_used == "gemini-3.5-flash-lite"
    assert planner_step.output["query_type"] == "order_status"
    assert planner_step.output["order_id"] == "1042"


# --------------------------------------------------------------------------
# CT-1.6.2 — retriever's LLM path wired through the real orchestrator.
# --------------------------------------------------------------------------
def test_retriever_step_captures_real_token_usage_when_llm_client_supplied():
    """golden-2 query (blender, no electronics/gift-card signal). Fake LLM
    returns the correct standard_30_day policy_id; pipeline should use it
    and capture real token usage on the retriever Step."""
    import json as _json
    planner_fake_json = _json.dumps({"query_type": "return_eligibility", "needs_order_lookup": True, "needs_policy_lookup": True, "order_id": "1042"})
    retriever_fake_json = _json.dumps({"policy_id": "standard_30_day"})

    class _MultiCallFakeModels:
        """Returns the planner JSON on the first call, retriever JSON on
        the second — both stages share one llm_client, same as a real
        pipeline run would."""
        def __init__(self):
            self._call_count = 0

        def generate_content(self, model, contents, config=None):
            self._call_count += 1
            usage = _FakeUsageMetadata(42, 8, 50) if self._call_count == 1 else _FakeUsageMetadata(30, 5, 35)
            text = planner_fake_json if self._call_count == 1 else retriever_fake_json
            return _FakeResponseWithUsage(text, usage)

    class _MultiCallFakeClient:
        def __init__(self):
            self.models = _MultiCallFakeModels()

    client = _MultiCallFakeClient()
    run = run_pipeline("Can I return order #1042, a blender bought 10 days ago?", llm_client=client)

    retriever_step = run.step("retriever")
    assert retriever_step is not None
    assert retriever_step.output["policy_id"] == "standard_30_day"
    assert retriever_step.token_usage == {"prompt_tokens": 30, "completion_tokens": 5, "total_tokens": 35}
    assert retriever_step.model_used == "gemini-3.5-flash-lite"
    # end-to-end correctness unaffected
    assert run.final_output["response_text"] == "Yes, eligible for return"


def test_retriever_step_has_no_token_usage_without_llm_client():
    run = run_pipeline("Can I return order #1042, a blender bought 10 days ago?")
    retriever_step = run.step("retriever")
    assert retriever_step.token_usage is None
    assert retriever_step.model_used is None
    assert retriever_step.output["policy_id"] == "standard_30_day"


def test_retriever_llm_path_falls_back_gracefully_on_malformed_response():
    import json as _json
    planner_fake_json = _json.dumps({"query_type": "return_eligibility", "needs_order_lookup": True, "needs_policy_lookup": True, "order_id": "1055"})

    class _MultiCallFakeModels:
        def __init__(self):
            self._call_count = 0

        def generate_content(self, model, contents, config=None):
            self._call_count += 1
            if self._call_count == 1:
                return _FakeResponseWithUsage(planner_fake_json, _FakeUsageMetadata(42, 8, 50))
            return _FakeResponseWithUsage("not valid json", _FakeUsageMetadata(10, 2, 12))

    class _MultiCallFakeClient:
        def __init__(self):
            self.models = _MultiCallFakeModels()

    client = _MultiCallFakeClient()
    with pytest.warns(RuntimeWarning):
        run = run_pipeline("Can I return order #1055, headphones bought 20 days ago?", llm_client=client)

    retriever_step = run.step("retriever")
    # fell back to keyword_based_retrieve -> correctly picks electronics_14_day
    assert retriever_step.output["policy_id"] == "electronics_14_day"
    assert retriever_step.token_usage is None  # nothing billed on the fallback path
    # correctness preserved end-to-end despite the fallback
    assert run.final_output["response_text"] == "No, outside the return window"


def test_retriever_force_policy_id_takes_priority_over_llm_client():
    """CT-1.1.10 stale-retrieval injection must still work identically even
    when an llm_client is supplied — force_policy_id always wins."""
    import json as _json
    planner_fake_json = _json.dumps({"query_type": "return_eligibility", "needs_order_lookup": True, "needs_policy_lookup": True, "order_id": "1055"})

    class _FakeModels:
        def generate_content(self, model, contents, config=None):
            # Retriever LLM path should NEVER be called when force_policy_id
            # is set — if this fires for the retriever stage, the priority
            # rule is broken.
            return _FakeResponseWithUsage(planner_fake_json, _FakeUsageMetadata(42, 8, 50))

    class _FakeClient:
        def __init__(self):
            self.models = _FakeModels()

    client = _FakeClient()
    run = run_pipeline(
        "Can I return order #1055, headphones bought 20 days ago?",
        llm_client=client,
        force_policy_id="standard_30_day",
    )
    retriever_step = run.step("retriever")
    assert retriever_step.output["policy_id"] == "standard_30_day"
    assert retriever_step.token_usage is None  # deterministic path, nothing billed
    assert run.final_output["response_text"] == "Yes, eligible for return"  # wrongly approved, as CT-1.1.10 expects


# --------------------------------------------------------------------------
# CT-1.6.3 — critic's LLM-phrased-reasoning path wired through the real
# orchestrator. Critically: decision-dependent exact_match golden tests
# (golden-2/golden-3) must still pass byte-for-byte, since executor's
# response_text for return_eligibility never reads `reasoning` on the
# happy path — only `decision`, which the LLM never touches.
# --------------------------------------------------------------------------
def test_critic_step_captures_real_token_usage_when_llm_client_supplied():
    """golden-2 query, full 3-stage fake client (planner -> retriever ->
    critic all share one llm_client, same as a real run). Verifies each
    stage captures its own usage independently and the final answer is
    still correct despite the reasoning text being LLM-rephrased."""
    import json as _json
    planner_fake_json = _json.dumps({"query_type": "return_eligibility", "needs_order_lookup": True, "needs_policy_lookup": True, "order_id": "1042"})
    retriever_fake_json = _json.dumps({"policy_id": "standard_30_day"})
    critic_fake_text = "Purchased 10 days ago, comfortably within the 30-day standard window."

    class _MultiCallFakeModels:
        def __init__(self):
            self._call_count = 0

        def generate_content(self, model, contents, config=None):
            self._call_count += 1
            if self._call_count == 1:
                return _FakeResponseWithUsage(planner_fake_json, _FakeUsageMetadata(42, 8, 50))
            if self._call_count == 2:
                return _FakeResponseWithUsage(retriever_fake_json, _FakeUsageMetadata(30, 5, 35))
            return _FakeResponseWithUsage(critic_fake_text, _FakeUsageMetadata(60, 12, 72))

    class _MultiCallFakeClient:
        def __init__(self):
            self.models = _MultiCallFakeModels()

    client = _MultiCallFakeClient()
    run = run_pipeline("Can I return order #1042, a blender bought 10 days ago?", llm_client=client)

    critic_step = run.step("critic")
    assert critic_step is not None
    assert critic_step.output["decision"] == "eligible"
    assert critic_step.output["reasoning"] == critic_fake_text
    assert critic_step.token_usage == {"prompt_tokens": 60, "completion_tokens": 12, "total_tokens": 72}
    assert critic_step.model_used == "gemini-3.5-flash-lite"

    # each stage captured its OWN usage, not a shared/overwritten value
    assert run.step("planner").token_usage == {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50}
    assert run.step("retriever").token_usage == {"prompt_tokens": 30, "completion_tokens": 5, "total_tokens": 35}

    # exact_match golden-2 check still passes — LLM rephrasing of
    # `reasoning` never touched `decision`, which is all executor reads
    # for the return_eligibility happy path
    assert run.final_output["response_text"] == "Yes, eligible for return"


def test_critic_step_has_no_token_usage_without_llm_client():
    run = run_pipeline("Can I return order #1042, a blender bought 10 days ago?")
    critic_step = run.step("critic")
    assert critic_step.token_usage is None
    assert critic_step.model_used is None
    assert critic_step.output["decision"] == "eligible"


def test_critic_llm_phrasing_does_not_break_injected_context_truncation():
    """CT-1.1.11 must still corrupt exactly the same thing even when the
    critic's reasoning is LLM-phrased — decision falls back to
    not_eligible, used_fallback=True, final response_text still the wrong
    (but deterministically wrong) fixed string."""
    import json as _json
    planner_fake_json = _json.dumps({"query_type": "return_eligibility", "needs_order_lookup": True, "needs_policy_lookup": True, "order_id": "1042"})
    retriever_fake_json = _json.dumps({"policy_id": "standard_30_day"})
    critic_fake_text = "Cannot confirm the purchase date, so eligibility is not established."

    class _MultiCallFakeModels:
        def __init__(self):
            self._call_count = 0

        def generate_content(self, model, contents, config=None):
            self._call_count += 1
            if self._call_count == 1:
                return _FakeResponseWithUsage(planner_fake_json, _FakeUsageMetadata(42, 8, 50))
            if self._call_count == 2:
                return _FakeResponseWithUsage(retriever_fake_json, _FakeUsageMetadata(30, 5, 35))
            return _FakeResponseWithUsage(critic_fake_text, _FakeUsageMetadata(20, 10, 30))

    class _MultiCallFakeClient:
        def __init__(self):
            self.models = _MultiCallFakeModels()

    client = _MultiCallFakeClient()
    run = run_pipeline(
        "Can I return order #1042, a blender bought 10 days ago?",
        llm_client=client,
        truncate_fields=["order_date", "status"],
    )

    critic_step = run.step("critic")
    assert critic_step.output["decision"] == "not_eligible"  # still wrong, as CT-1.1.11 expects
    assert critic_step.output["used_fallback"] is True
    assert critic_step.output["reasoning"] == critic_fake_text
    assert run.final_output["response_text"] == "No, outside the return window"
