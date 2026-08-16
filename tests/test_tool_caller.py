"""
Unit tests for tool_caller.py (CT-1.1.3).

Run with:
    pytest test_tool_caller.py -v

Covers:
  - get_order_status / issue_refund mock tools directly
  - tool_caller_agent golden-path routing (order_status vs refund)
  - error handling for unknown order_id
  - CT-1.1.8 hallucinated-tool-argument injection (force_order_id)
  - CT-1.1.9 schema-mismatch injection (force_amount)
"""

import pytest

from tool_caller import (
    AGENT_ROLE,
    OrderNotFoundError,
    ToolArgSchemaError,
    TOOL_CALLER_OUTPUT_SCHEMA,
    call_tool,
    get_order_status,
    issue_refund,
    tool_caller_agent,
)


# --------------------------------------------------------------------------
# Direct mock-tool tests
# --------------------------------------------------------------------------

def test_get_order_status_known_order():
    result = get_order_status("1042")
    assert result["order_id"] == "1042"
    assert result["item"] == "blender"
    assert result["status"] == "delivered"


def test_get_order_status_unknown_order_raises():
    with pytest.raises(OrderNotFoundError):
        get_order_status("9999")


def test_issue_refund_happy_path():
    result = issue_refund("1042", 49.99)
    assert result["status"] == "confirmed"
    assert result["refund_amount"] == 49.99
    assert result["confirmation_id"] == "MOCK-REFUND-1042"


def test_issue_refund_never_touches_real_payment_system():
    # No network/IO side effects — just confirms the return shape is a
    # plain mock dict, nothing that could represent a real transaction.
    result = issue_refund("1042", 10)
    assert set(result.keys()) == {"order_id", "refund_amount", "confirmation_id", "status"}


def test_issue_refund_rejects_non_numeric_amount():
    with pytest.raises(ToolArgSchemaError):
        issue_refund("1042", "49.99 dollars")


def test_issue_refund_rejects_bool_amount():
    # bool is a subclass of int in Python — explicitly excluded because a
    # True/False amount is never a valid schema value.
    with pytest.raises(ToolArgSchemaError):
        issue_refund("1042", True)


def test_issue_refund_unknown_order_raises():
    with pytest.raises(OrderNotFoundError):
        issue_refund("9999", 10.0)


# --------------------------------------------------------------------------
# tool_caller_agent golden-path tests (matches CausalTrace_Toy_Pipeline_
# Test_Cases.md golden-1 / golden-5 flows)
# --------------------------------------------------------------------------

def test_agent_routes_order_status_query_to_get_order_status():
    out = tool_caller_agent({
        "query_type": "order_status",
        "order_id": "1042",
        "raw_query": "Where's my order #1042?",
    })
    assert out["tool_name"] == "get_order_status"
    assert out["error"] is None
    assert out["result"]["order_id"] == "1042"
    assert out["result"]["item"] == "blender"


def test_agent_routes_refund_query_to_issue_refund():
    out = tool_caller_agent({
        "query_type": "refund",
        "order_id": "1042",
        "raw_query": "Refund order #1042, I already confirmed eligibility.",
    })
    assert out["tool_name"] == "issue_refund"
    assert out["error"] is None
    assert out["result"]["status"] == "confirmed"
    # Defaults to the fixture's order_total when no explicit amount given
    assert out["result"]["refund_amount"] == 49.99


def test_agent_output_matches_declared_schema_keys():
    out = tool_caller_agent({
        "query_type": "order_status",
        "order_id": "1042",
        "raw_query": "Where's my order #1042?",
    })
    assert set(out.keys()) == set(TOOL_CALLER_OUTPUT_SCHEMA["required"])


def test_agent_surfaces_unknown_order_as_error_not_exception():
    # The agent interface should never raise — errors are surfaced in the
    # output dict so the pipeline run completes and the causal engine has
    # something to replay against.
    out = tool_caller_agent({
        "query_type": "order_status",
        "order_id": "9999",
        "raw_query": "Where's my order #9999?",
    })
    assert out["result"] is None
    assert "9999" in out["error"]


def test_agent_role_constant():
    assert AGENT_ROLE == "tool_caller"


# --------------------------------------------------------------------------
# CT-1.1.8 — hallucinated tool argument
# --------------------------------------------------------------------------

def test_injected_hallucinated_tool_arg_calls_wrong_order():
    planner_output = {
        "query_type": "order_status",
        "order_id": "1042",
        "raw_query": "Where's my order #1042?",
    }
    out = call_tool(planner_output, force_order_id="1099")

    # The tool was called with the wrong id...
    assert out.args["order_id"] == "1099"
    # ...and the customer asked about a different order, so the returned
    # order_id doesn't match what they actually asked for. This is the
    # observable signal the causal engine's outcome-comparison (CT-2.1.4)
    # checks against.
    assert out.result["order_id"] != "1042"
    assert out.result["order_id"] == "1099"


def test_injected_hallucinated_tool_arg_does_not_error():
    # Important: this failure mode is silent, not an exception — #1099 is a
    # valid order_id, just the wrong one. That's what makes it a
    # hallucinated-argument bug rather than a crash.
    planner_output = {
        "query_type": "order_status",
        "order_id": "1042",
        "raw_query": "Where's my order #1042?",
    }
    out = call_tool(planner_output, force_order_id="1099")
    assert out.error is None


# --------------------------------------------------------------------------
# CT-1.1.9 — schema mismatch
# --------------------------------------------------------------------------

def test_injected_schema_mismatch_surfaces_as_error():
    planner_output = {
        "query_type": "refund",
        "order_id": "1042",
        "raw_query": "Refund order #1042, I already confirmed eligibility.",
    }
    out = call_tool(planner_output, force_amount="49.99 dollars")

    assert out.result is None
    assert out.error is not None
    assert "numeric" in out.error


def test_injected_schema_mismatch_preserves_bad_arg_for_inspection():
    # The bad arg should still show up in `args` (not silently corrected)
    # so the causal engine / dashboard can display exactly what was sent.
    planner_output = {
        "query_type": "refund",
        "order_id": "1042",
        "raw_query": "Refund order #1042, I already confirmed eligibility.",
    }
    out = call_tool(planner_output, force_amount="49.99 dollars")
    assert out.args["amount"] == "49.99 dollars"


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
