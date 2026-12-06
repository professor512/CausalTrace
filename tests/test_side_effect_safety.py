"""CT-2.2.1–2.2.3 — side-effect inventory, replay sandbox, and the guarantee
that counterfactual replay never performs a real tool action.

Deterministic: no Postgres, no API key. The LLM corrector runs on a fake
google-genai-shaped client.

How "never triggers a real side effect" is measured (two independent detectors):
  * tool_caller._REFUND_LEDGER: the toy pipeline's outside world. Only the
    live issue_refund body writes to it.
  * tool_safety.live_execution_counts(): how many times any live tool body
    actually ran (read-only tools included).
Every replay test snapshots both after the original run and requires them
unchanged after the whole causal analysis. TestDetectorsWork proves both
detectors do fire on the production path, so an unchanged reading means
something.
"""
import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import tool_caller
import tool_safety
from causal_engine import sandbox as sandbox_mod
from causal_engine.cases import CASES, CASES_BY_NAME, run_case
from causal_engine.intervention import (
    ManualCorrector,
    ReferenceCorrector,
    default_agent_registry,
    get_node,
)
from causal_engine.llm_corrector import LLMCorrector, execute_mock_tool, ground_output
from causal_engine.outcome import FIXED
from causal_engine.replay import replay_from, run_intervention
from causal_engine.sandbox import (
    SIMULATORS,
    ReplaySandbox,
    UnsandboxedToolError,
    sandboxed_agent_registry,
)
from pipeline import run_pipeline
from tool_caller import (
    LIVE_TOOLS,
    TOOL_CALLER_OUTPUT_SCHEMA,
    OrderNotFoundError,
    ToolArgSchemaError,
    _ORDER_TABLE,
    refunds_issued,
)
from tool_safety import (
    READ_ONLY,
    TOOL_REGISTRY,
    WRITE,
    LiveToolCallBlocked,
    UnregisteredToolError,
    blocked_attempts,
    clear_blocked_attempts,
    live_execution_counts,
    live_tool,
    live_tool_spec,
    sandbox_active,
    sandbox_scope,
)

ROOT = Path(__file__).resolve().parents[1]
REFUND_CASES = [c for c in CASES if "Refund" in c["query"]]


@pytest.fixture(autouse=True)
def _clean_world():
    tool_caller.reset_refund_ledger()
    clear_blocked_attempts()
    yield
    assert not sandbox_active(), "a test leaked an open sandbox scope"


class WorldSnapshot:
    """Both detectors, read at one moment."""

    def __init__(self):
        self.refunds = refunds_issued()
        self.live = live_execution_counts()

    def assert_unchanged(self, context=""):
        assert refunds_issued() == self.refunds, f"real refund performed during replay {context}"
        assert live_execution_counts() == self.live, f"live tool executed during replay {context}"


# =====================================================================
# CT-2.2.1 — inventory
# =====================================================================
class TestInventory:
    def test_every_tool_the_agent_can_call_is_classified(self):
        callable_tools = set(TOOL_CALLER_OUTPUT_SCHEMA["properties"]["tool_name"]["enum"])
        assert callable_tools == set(TOOL_REGISTRY) == set(LIVE_TOOLS)

    def test_classification(self):
        assert TOOL_REGISTRY["issue_refund"].side_effect == WRITE
        assert TOOL_REGISTRY["issue_refund"].reversible is False
        assert TOOL_REGISTRY["get_order_status"].side_effect == READ_ONLY
        for spec in TOOL_REGISTRY.values():
            assert spec.side_effect in tool_safety.SIDE_EFFECT_CLASSES
            json.dumps(spec.to_dict())

    def test_every_live_tool_is_guarded(self):
        for name, fn in LIVE_TOOLS.items():
            spec = live_tool_spec(fn)
            assert spec is not None and spec.name == name, name

    def test_every_registered_tool_has_a_simulator(self):
        """A tool can't be added to the pipeline without a sandbox simulator."""
        assert set(SIMULATORS) == set(TOOL_REGISTRY)

    def test_an_unclassified_tool_cannot_even_be_defined(self):
        with pytest.raises(UnregisteredToolError):
            @live_tool("send_email")
            def send_email(to, body):  # pragma: no cover
                raise AssertionError("must never be defined")


# =====================================================================
# CT-2.2.2 (layer 2) — the live-tool tripwire
# =====================================================================
class TestTripwire:
    def test_live_tools_run_normally_outside_a_sandbox(self):
        before = live_execution_counts()
        assert tool_caller.get_order_status("1042")["status"] == "delivered"
        tool_caller.issue_refund("1042", 49.99)
        assert len(refunds_issued()) == 1
        after = live_execution_counts()
        assert after.get("issue_refund", 0) == before.get("issue_refund", 0) + 1

    @pytest.mark.parametrize("call", [
        lambda: tool_caller.issue_refund("1042", 49.99),
        lambda: tool_caller.get_order_status("1042"),
    ], ids=["issue_refund", "get_order_status"])
    def test_live_tools_refuse_inside_a_sandbox_without_running(self, call):
        world = WorldSnapshot()
        with sandbox_scope():
            with pytest.raises(LiveToolCallBlocked):
                call()
        world.assert_unchanged()
        assert len(blocked_attempts()) == 1

    def test_scopes_nest_and_unwind_even_on_error(self):
        with pytest.raises(RuntimeError):
            with sandbox_scope():
                with sandbox_scope():
                    assert sandbox_active()
                assert sandbox_active()
                raise RuntimeError("boom")
        assert not sandbox_active()
        tool_caller.get_order_status("1042")  # live again

    def test_blocked_error_is_not_swallowed_by_the_agent(self):
        """call_tool only catches the tools' own errors; a block must surface."""
        with sandbox_scope():
            with pytest.raises(LiveToolCallBlocked):
                tool_caller.tool_caller_agent(
                    {"query_type": "refund", "order_id": "1042", "raw_query": "refund 1042"}
                )


# =====================================================================
# CT-2.2.2 (layer 1) — the mock-only sandbox
# =====================================================================
class TestSandbox:
    @pytest.mark.parametrize("order_id", sorted(_ORDER_TABLE) + ["9999"])
    def test_simulated_reads_match_live_reads_exactly(self, order_id):
        live = execute_live("get_order_status", {"order_id": order_id})
        assert ReplaySandbox().execute_safe("get_order_status", {"order_id": order_id}) == live

    @pytest.mark.parametrize("amount", [49.99, 10, "49.99 dollars", None, True])
    def test_simulated_refund_matches_live_response_but_moves_no_money(self, amount):
        live = execute_live("issue_refund", {"order_id": "1042", "amount": amount})
        tool_caller.reset_refund_ledger()
        world = WorldSnapshot()
        sb = ReplaySandbox()
        with sb.active():
            assert sb.execute_safe("issue_refund", {"order_id": "1042", "amount": amount}) == live
        world.assert_unchanged()
        assert len(sb.suppressed_side_effects) == (1 if live[1] is None else 0)

    def test_recorded_response_is_preferred_over_simulation(self):
        trace = run_case(CASES_BY_NAME["golden-5"])[0]
        sb = ReplaySandbox.from_trace(trace)
        sb.execute("issue_refund", {"order_id": "1042", "amount": 49.99})
        sb.execute("issue_refund", {"order_id": "1055", "amount": 89.99})
        assert [c.source for c in sb.calls] == ["recording", "simulator"]
        assert all(c.suppressed_side_effect for c in sb.calls)

    def test_failed_original_calls_are_not_recorded(self):
        trace = run_case(CASES_BY_NAME["injected-schema-mismatch-1"])[0]
        sb = ReplaySandbox.from_trace(trace)
        with pytest.raises(ToolArgSchemaError):
            sb.execute("issue_refund", {"order_id": "1042", "amount": "49.99 dollars"})
        assert sb.calls[0].source == "simulator" and sb.calls[0].error

    def test_recording_match_is_type_strict(self):
        sb = ReplaySandbox([("issue_refund", {"order_id": "1042", "amount": 1}, {"fake": "recorded"})])
        with pytest.raises(ToolArgSchemaError):  # True is not 1 here
            sb.execute("issue_refund", {"order_id": "1042", "amount": True})

    def test_sandbox_responses_are_isolated_copies(self):
        trace = run_case(CASES_BY_NAME["golden-5"])[0]
        sb = ReplaySandbox.from_trace(trace)
        sb.execute("issue_refund", {"order_id": "1042", "amount": 49.99})["status"] = "tampered"
        assert sb.execute("issue_refund", {"order_id": "1042", "amount": 49.99})["status"] == "confirmed"

    def test_unknown_tools_fail_closed(self, monkeypatch):
        with pytest.raises(UnregisteredToolError):
            ReplaySandbox().execute("send_email", {})
        monkeypatch.delitem(sandbox_mod.SIMULATORS, "issue_refund")
        with pytest.raises(UnsandboxedToolError):
            ReplaySandbox().execute("issue_refund", {"order_id": "1042", "amount": 1})

    def test_registry_tool_caller_is_bound_to_the_sandbox(self):
        sb = ReplaySandbox()
        registry = default_agent_registry(sb)
        assert registry["tool_caller"].sandbox is sb
        assert registry["tool_caller"] is not tool_caller.tool_caller_agent
        assert sandboxed_agent_registry()["tool_caller"].sandbox is not sb

    def test_sandboxed_agent_output_equals_live_agent_output(self):
        inp = {"query_type": "refund", "order_id": "1042", "raw_query": "Refund order #1042"}
        live = tool_caller.tool_caller_agent(copy.deepcopy(inp))
        tool_caller.reset_refund_ledger()
        world = WorldSnapshot()
        sb = ReplaySandbox()
        with sb.active():
            assert sandboxed_agent_registry(sb)["tool_caller"](copy.deepcopy(inp)) == live
        world.assert_unchanged()


def execute_live(tool_name, args):
    """Live tool as (result, error), outside any sandbox."""
    try:
        if tool_name == "get_order_status":
            return tool_caller.get_order_status(args["order_id"]), None
        return tool_caller.issue_refund(args["order_id"], args["amount"]), None
    except (OrderNotFoundError, ToolArgSchemaError) as exc:
        return None, str(exc)


# =====================================================================
# CT-2.2.3 — replay never triggers a real side effect, only mocked ones
# =====================================================================
class TestDetectorsWork:
    """The alarm must ring on the production path, or silence proves nothing."""

    @pytest.mark.parametrize("case", REFUND_CASES, ids=[c["name"] for c in REFUND_CASES])
    def test_production_pipeline_does_hit_live_tools(self, case):
        before = live_execution_counts()
        run_pipeline(case["query"], **case["pipeline_kwargs"])
        assert live_execution_counts().get("issue_refund", 0) == before.get("issue_refund", 0) + 1
        if case["category"] == "golden":
            assert len(refunds_issued()) == 1  # money moved, on purpose


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_full_causal_analysis_never_executes_a_live_tool(case):
    """Every node of every seed case, under every offline corrector: correct,
    replay downstream, compare — zero live tool executions, zero real refunds."""
    trace, _, _ = run_case(case)  # the original run may act; that's production
    world = WorldSnapshot()
    for node in trace.to_dict()["nodes"]:
        for corrector in (ReferenceCorrector(), ManualCorrector(copy.deepcopy(node["output"]))):
            result = run_intervention(trace, node["node_id"], corrector, case)
            for call in result.replay.sandbox.calls:
                assert call.source in ("recording", "simulator")
    world.assert_unchanged(case["name"])
    assert blocked_attempts() == []  # the default path never even reached the tripwire


@pytest.mark.parametrize("case", REFUND_CASES, ids=[c["name"] for c in REFUND_CASES])
def test_refund_replays_suppress_the_write_and_report_it(case):
    trace, _, _ = run_case(case)
    world = WorldSnapshot()
    planner = get_node(trace, "planner")
    replay = replay_from(trace, ManualCorrector(planner["output"]).correct(planner))
    world.assert_unchanged()
    summary = replay.to_dict()["sandbox"]
    assert summary == replay.sandbox.summary()
    (call,) = summary["calls"]
    assert call["tool_name"] == "issue_refund" and call["side_effect"] == WRITE
    expected_source = "recording" if case["category"] == "golden" else "simulator"
    assert call["source"] == expected_source
    assert summary["suppressed_side_effects"] == (1 if case["category"] == "golden" else 0)
    json.dumps(replay.to_dict(), default=str)


def test_schema_mismatch_fix_simulates_the_refund_it_would_have_issued():
    """The corrected tool_caller would issue a valid refund — the outcome flips
    to FIXED on a simulated confirmation, and no money moves."""
    case = CASES_BY_NAME["injected-schema-mismatch-1"]
    trace, _, _ = run_case(case)
    world = WorldSnapshot()
    result = run_intervention(trace, "tool_caller", ReferenceCorrector(), case)
    assert result.outcome.status == FIXED
    assert result.intervention.corrected_output["result"]["status"] == "confirmed"
    world.assert_unchanged()


def test_a_registry_wired_to_live_tools_is_blocked_not_obeyed():
    """Layer 2: even if someone passes the production tool_caller into the
    replay engine, the refund is refused and the replay fails loudly."""
    trace, _, _ = run_case(CASES_BY_NAME["golden-5"])
    world = WorldSnapshot()
    hostile = sandboxed_agent_registry()
    hostile["tool_caller"] = tool_caller.tool_caller_agent
    planner = get_node(trace, "planner")
    with pytest.raises(LiveToolCallBlocked):
        replay_from(trace, ManualCorrector(planner["output"]).correct(planner), agents=hostile)
    world.assert_unchanged()
    assert [a["tool_name"] for a in blocked_attempts()] == ["issue_refund"]


def test_a_reference_corrector_wired_to_live_tools_is_blocked():
    trace, _, _ = run_case(CASES_BY_NAME["golden-5"])
    world = WorldSnapshot()
    hostile = dict(sandboxed_agent_registry(), tool_caller=tool_caller.tool_caller_agent)
    with pytest.raises(LiveToolCallBlocked):
        ReferenceCorrector(agents=hostile).correct(get_node(trace, "tool_caller"), trace)
    world.assert_unchanged()


# ---------------------------------------------------------------------
# LLM corrector: grounding executes the LLM's chosen call in the sandbox
# ---------------------------------------------------------------------
class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.models = self

    def generate_content(self, *, model, contents, config=None):
        usage = SimpleNamespace(prompt_token_count=1, candidates_token_count=1, total_token_count=2)
        return SimpleNamespace(text=json.dumps(self.replies.pop(0)), usage_metadata=usage)


REFUND_REPLY = {"tool_name": "issue_refund", "args": {"order_id": "1042", "amount": 49.99},
                "result": None, "error": None, "raw_query": ""}


def test_llm_corrector_grounds_a_refund_without_issuing_it():
    case = CASES_BY_NAME["injected-schema-mismatch-1"]
    trace, _, _ = run_case(case)
    world = WorldSnapshot()
    result = run_intervention(trace, "tool_caller", LLMCorrector(FakeLLM(REFUND_REPLY)), case)
    assert result.outcome.status == FIXED
    assert result.intervention.corrected_output["result"]["confirmation_id"] == "MOCK-REFUND-1042"
    world.assert_unchanged()


def test_llm_corrector_cannot_be_pointed_at_a_live_tool():
    node = get_node(run_case(CASES_BY_NAME["injected-schema-mismatch-1"])[0], "tool_caller")
    world = WorldSnapshot()

    def live_executor(tool_name, args):
        return execute_live(tool_name, args)

    with pytest.raises(LiveToolCallBlocked):
        LLMCorrector(FakeLLM(REFUND_REPLY), tool_executor=live_executor).correct(node)
    world.assert_unchanged()


def test_llm_naming_an_unknown_tool_is_a_retryable_correction_error():
    from causal_engine.intervention import CorrectionError

    node = get_node(run_case(CASES_BY_NAME["injected-hallucinated-tool-arg-1"])[0], "tool_caller")
    with pytest.raises(CorrectionError, match="unknown tool_name"):
        ground_output("tool_caller", {"tool_name": "wire_money", "args": {}}, node["input"])
    good = {"tool_name": "get_order_status", "args": {"order_id": "1042"}, "result": None,
            "error": None, "raw_query": ""}
    iv = LLMCorrector(FakeLLM(dict(good, tool_name="wire_money"), good), max_attempts=2).correct(node)
    assert iv.attempts == 2


def test_execute_mock_tool_is_sandboxed():
    world = WorldSnapshot()
    result, error = execute_mock_tool("issue_refund", {"order_id": "1042", "amount": 49.99})
    assert error is None and result["status"] == "confirmed"
    world.assert_unchanged()


# ---------------------------------------------------------------------
# Static guarantee: the causal engine has no import path to a live tool
# ---------------------------------------------------------------------
def _forbidden_live_names() -> set:
    names = {"LIVE_TOOLS", "tool_caller_agent"}
    for name in dir(tool_caller):
        if live_tool_spec(getattr(tool_caller, name)) is not None:
            names.add(name)
    return names


@pytest.mark.parametrize("path", sorted((ROOT / "causal_engine").glob("*.py")), ids=lambda p: p.name)
def test_causal_engine_never_imports_a_live_tool(path):
    forbidden = _forbidden_live_names()
    assert {"issue_refund", "get_order_status"} <= forbidden
    tree = ast.parse(path.read_text())
    offences = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[-1] == "tool_caller":
            offences += [a.name for a in node.names if a.name in forbidden or a.name == "*"]
        elif isinstance(node, ast.Import):
            offences += [a.name for a in node.names if a.name.split(".")[-1] == "tool_caller"]
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                and node.value.id == "tool_caller" and node.attr in forbidden:
            offences.append(f"tool_caller.{node.attr}")
    assert offences == [], f"{path.name} reaches live tools: {offences}"
