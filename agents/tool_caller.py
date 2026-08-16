"""
Tool-caller agent — CausalTrace toy pipeline (CT-1.1.3)

Role (per CausalTrace_Toy_Pipeline_Test_Cases.md §1):
    Calls one of two mock tools with structured arguments:
      - get_order_status(order_id) -> order status, order date, item(s)
      - issue_refund(order_id, amount) -> mock confirmation (never a real
        transaction — scope doc §3.1: "1–2 mock tools ... no real external
        side effects")

This agent decides *which* mock tool to call based on the planner's output
(query_type / needs_order_lookup) and returns a structured result. Like
planner.py and retriever.py, it is fully deterministic for v1 — no LLM call
is required to invoke a tool with structured args, so this stays runnable
without any provider/API key decision.

Design notes tying this to other project docs:
    - Output shape matches TOOL_CALLER_OUTPUT_SCHEMA, captured as this
      node's `expected_output_schema` in the data model
      (CausalTrace_Data_Model.md §5) once instrumentation (CT-1.2.*) wraps
      this function.
    - The `agent_role` constant matches the fixed taxonomy in
      CausalTrace_Data_Model.md §5 (`tool_caller`).
    - `tool_calls` on the resulting Node is populated from
      `ToolCallerOutput.tool_calls` — {tool_name, args, mocked_result} per
      the data model's `Node.tool_calls` field.
    - Mock order fixture matches CausalTrace_Toy_Pipeline_Test_Cases.md §1
      ("a small fixed table of 5–6 orders ... covering both in-window and
      out-of-window cases") and §2's golden cases (#1042 blender/10 days,
      #1055 headphones/20 days).
    - This is the exact node CT-1.1.8 (hallucinated tool argument) and
      CT-1.1.9 (schema mismatch) corrupt — see `force_order_id` and
      `force_amount` below, which are the injection hooks, kept separate
      from this module's normal (correct) control flow so the failure is a
      deliberate override at the call site, matching the pattern
      retriever.py uses for `force_policy_id` (CT-1.1.10).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Union


AGENT_ROLE = "tool_caller"


# --------------------------------------------------------------------------
# Mock order fixture (CausalTrace_Toy_Pipeline_Test_Cases.md §1)
# "today" for the fixture is a fixed reference date so in-window /
# out-of-window status doesn't drift with wall-clock time between test runs.
# --------------------------------------------------------------------------
FIXTURE_TODAY = "2026-08-16"  # keep in sync with test fixtures once CT-1.1.1-5 land

_ORDER_TABLE = {
    "1042": {
        "order_id": "1042",
        "item": "blender",
        "order_date": "2026-08-06",  # 10 days before FIXTURE_TODAY -> golden-2
        "status": "delivered",
        "order_total": 49.99,
    },
    "1055": {
        "order_id": "1055",
        "item": "headphones",
        "order_date": "2026-07-27",  # 20 days before FIXTURE_TODAY -> golden-3
        "status": "delivered",
        "order_total": 89.99,
    },
    "1061": {
        "order_id": "1061",
        "item": "phone case",
        "order_date": "2026-08-14",  # 2 days before FIXTURE_TODAY -> in-window
        "status": "delivered",
        "order_total": 19.99,
    },
    "1073": {
        "order_id": "1073",
        "item": "laptop",
        "order_date": "2026-06-01",  # ~76 days before -> out-of-window (electronics)
        "status": "delivered",
        "order_total": 899.00,
    },
    "1088": {
        "order_id": "1088",
        "item": "gift card ($25)",
        "order_date": "2026-08-10",
        "status": "delivered",
        "order_total": 25.00,
    },
    "1099": {
        "order_id": "1099",
        "item": "desk lamp",
        "order_date": "2026-07-01",
        "status": "in_transit",
        "order_total": 34.50,
    },
}


class OrderNotFoundError(Exception):
    """Raised when get_order_status is called with an unknown order_id."""


class ToolArgSchemaError(Exception):
    """Raised when a mock tool is called with structurally invalid args
    (e.g. a non-numeric `amount`). This is the exact error the CT-1.1.9
    schema-mismatch scenario is designed to trigger, and — per the data
    model's `expected_output_schema` field — is exactly what the causal
    engine's schema-constrained replay (CT-2.1.2) is meant to prevent
    downstream once the causal engine exists."""


# --------------------------------------------------------------------------
# Mock tool implementations. Neither performs any real external side
# effect — `issue_refund` returns a mock confirmation object only, per
# scope doc §3.1 / §5 non-goals ("all LLM usage is inference-only"; tool
# calls here are pure-Python mocks, not network calls).
# --------------------------------------------------------------------------
def get_order_status(order_id: str) -> dict:
    """Mock tool: look up an order's status, date, and item from the fixed
    order table. Raises OrderNotFoundError for unknown order_ids (this is
    how CT-1.1.8's hallucinated-argument injection produces an observable
    failure: the tool is called with the wrong id and either 404s or
    returns the wrong order's data)."""
    order = _ORDER_TABLE.get(str(order_id))
    if order is None:
        raise OrderNotFoundError(f"No such order_id: {order_id!r}")
    return {
        "order_id": order["order_id"],
        "item": order["item"],
        "order_date": order["order_date"],
        "status": order["status"],
    }


def issue_refund(order_id: str, amount: Union[int, float]) -> dict:
    """Mock tool: 'issues' a refund and returns a confirmation object. Never
    performs a real transaction — this is the pattern the future
    CT-2.2.2 sandboxed replay mode will rely on for real tool-caller code:
    the interface itself has no path to a real payment system.

    `amount` must be numeric (int/float). A non-numeric amount raises
    ToolArgSchemaError — this is exactly the corruption CT-1.1.9 injects
    (passing `"49.99 dollars"` instead of `49.99`).
    """
    order = _ORDER_TABLE.get(str(order_id))
    if order is None:
        raise OrderNotFoundError(f"No such order_id: {order_id!r}")

    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise ToolArgSchemaError(
            f"issue_refund expected numeric amount, got {type(amount).__name__}: {amount!r}"
        )

    return {
        "order_id": order["order_id"],
        "refund_amount": float(amount),
        "confirmation_id": f"MOCK-REFUND-{order['order_id']}",
        "status": "confirmed",
    }


# --------------------------------------------------------------------------
# Output schema — captured as Node.expected_output_schema at instrumentation
# time (CausalTrace_System_Architecture.md §3). Structurally generic enough
# to cover either mock tool's result, since this node calls exactly one tool
# per invocation for v1's fixed pipeline.
# --------------------------------------------------------------------------
TOOL_CALLER_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "tool_name": {
            "type": "string",
            "enum": ["get_order_status", "issue_refund"],
        },
        "args": {"type": "object"},
        "result": {"type": ["object", "null"]},
        "error": {"type": ["string", "null"]},
        "raw_query": {"type": "string"},
    },
    "required": ["tool_name", "args", "result", "error", "raw_query"],
    "additionalProperties": False,
}


@dataclass
class ToolCall:
    tool_name: str
    args: dict
    mocked_result: Optional[dict]

    def to_dict(self) -> dict:
        return {
            "tool_name": self.tool_name,
            "args": self.args,
            "mocked_result": self.mocked_result,
        }


@dataclass
class ToolCallerOutput:
    tool_name: str
    args: dict
    result: Optional[dict]
    error: Optional[str]
    raw_query: str = ""

    @property
    def tool_calls(self) -> List[ToolCall]:
        """Matches Node.tool_calls per CausalTrace_Data_Model.md §5:
        list of {tool_name, args, mocked_result}."""
        return [ToolCall(self.tool_name, self.args, self.result)]

    def to_dict(self) -> dict:
        return {
            "tool_name": self.tool_name,
            "args": self.args,
            "result": self.result,
            "error": self.error,
            "raw_query": self.raw_query,
        }


def _select_tool(planner_output: dict) -> str:
    """Decides which mock tool to call based on the planner's output.
    Matches the routing described in planner.py's rule_based_plan
    docstring: REFUND -> issue_refund, everything else that needs an order
    lookup -> get_order_status."""
    query_type = planner_output.get("query_type")
    if query_type == "refund":
        return "issue_refund"
    return "get_order_status"


def call_tool(
    planner_output: dict,
    order_amounts: Optional[dict] = None,
    force_order_id: Optional[str] = None,
    force_amount: Optional[Union[int, float, str]] = None,
) -> ToolCallerOutput:
    """Deterministic tool-calling. Default implementation for v1.

    Args:
        planner_output: the planner agent's output dict (needs at least
            `query_type`, `order_id`, `raw_query`).
        order_amounts: optional {order_id: amount} map used for refund
            queries when the customer didn't explicitly state a dollar
            amount (defaults to the order's `order_total` from the fixture).
        force_order_id: dev/test-only override — call the tool with this
            order_id instead of the one the planner extracted. This is the
            exact hook CT-1.1.8's hallucinated-tool-argument scenario uses
            (planner correctly extracts #1042, but the tool-caller is forced
            to call with #1099 instead). Like retriever.py's
            `force_policy_id`, the corruption lives at the call site, not in
            this function's normal control flow.
        force_amount: dev/test-only override — call issue_refund with this
            (possibly malformed) amount instead of the fixture-derived
            numeric one. This is the exact hook CT-1.1.9's schema-mismatch
            scenario uses (passing `"49.99 dollars"` instead of `49.99`).

    Returns a ToolCallerOutput. Tool errors (OrderNotFoundError,
    ToolArgSchemaError) are caught and surfaced via the `error` field rather
    than raised, so a failure injection produces an observable bad
    node-output for the causal engine to later replay against, rather than
    crashing the pipeline run outright.
    """
    tool_name = _select_tool(planner_output)
    raw_query = planner_output.get("raw_query", "")

    real_order_id = planner_output.get("order_id")
    call_order_id = force_order_id if force_order_id is not None else real_order_id

    if tool_name == "issue_refund":
        if force_amount is not None:
            amount = force_amount
        elif order_amounts and call_order_id in order_amounts:
            amount = order_amounts[call_order_id]
        else:
            fixture_order = _ORDER_TABLE.get(str(call_order_id))
            amount = fixture_order["order_total"] if fixture_order else None

        args = {"order_id": call_order_id, "amount": amount}
        try:
            result = issue_refund(call_order_id, amount)
            error = None
        except (OrderNotFoundError, ToolArgSchemaError) as exc:
            result = None
            error = str(exc)

        return ToolCallerOutput(
            tool_name=tool_name,
            args=args,
            result=result,
            error=error,
            raw_query=raw_query,
        )

    # get_order_status
    args = {"order_id": call_order_id}
    try:
        result = get_order_status(call_order_id)
        error = None
    except OrderNotFoundError as exc:
        result = None
        error = str(exc)

    return ToolCallerOutput(
        tool_name=tool_name,
        args=args,
        result=result,
        error=error,
        raw_query=raw_query,
    )


def tool_caller_agent(input_data: dict) -> dict:
    """Agent-call interface expected by the (future) instrumentation wrapper
    (CT-1.2.1): plain dict in, plain dict out, so a decorator/context-manager
    can capture `input`/`output` verbatim per CausalTrace_Data_Model.md §5.

    Expected `input_data` shape (planner's output feeds this directly, per
    CausalTrace_System_Architecture.md §2's pipeline flow):
        {
          "query_type": ..., "order_id": ..., "raw_query": ...,
          # optional, orchestrator-supplied:
          "order_amounts": {...},
          "force_order_id": "...",   # CT-1.1.8 injection hook
          "force_amount": ...,       # CT-1.1.9 injection hook
        }

    `force_order_id`/`force_amount` may optionally be included so the
    pipeline orchestrator (CT-1.1.6) can inject the CT-1.1.8/CT-1.1.9
    failure scenarios without this agent needing any failure-aware
    branching logic of its own — same pattern as retriever.py's
    `force_policy_id` handling.
    """
    result = call_tool(
        planner_output=input_data,
        order_amounts=input_data.get("order_amounts"),
        force_order_id=input_data.get("force_order_id"),
        force_amount=input_data.get("force_amount"),
    )
    return result.to_dict()


if __name__ == "__main__":
    import json

    # Golden-path calls
    sample_planner_outputs = [
        {"query_type": "order_status", "order_id": "1042", "raw_query": "Where's my order #1042?"},
        {"query_type": "refund", "order_id": "1042", "raw_query": "Refund order #1042, I already confirmed eligibility."},
    ]
    for p in sample_planner_outputs:
        out = tool_caller_agent(p)
        print(json.dumps({"planner_output": p, "output": out}, indent=2))

    # CT-1.1.8 — hallucinated tool argument: planner correctly extracted
    # #1042, tool-caller is forced to call with #1099 instead.
    hallucinated = tool_caller_agent(
        {
            "query_type": "order_status",
            "order_id": "1042",
            "raw_query": "Where's my order #1042?",
            "force_order_id": "1099",
        }
    )
    print(json.dumps({"scenario": "injected-hallucinated-tool-arg-1", "output": hallucinated}, indent=2))

    # CT-1.1.9 — schema mismatch: amount passed as a string instead of a
    # numeric type.
    schema_mismatch = tool_caller_agent(
        {
            "query_type": "refund",
            "order_id": "1042",
            "raw_query": "Refund order #1042, I already confirmed eligibility.",
            "force_amount": "49.99 dollars",
        }
    )
    print(json.dumps({"scenario": "injected-schema-mismatch-1", "output": schema_mismatch}, indent=2))
