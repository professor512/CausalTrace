"""
Tool-caller agent — CausalTrace toy pipeline (CT-1.1.3, instrumented per CT-1.2.4,
side-effect-guarded per CT-2.2.2)

The two tools below are the pipeline's *live* (production) tools. Both are
registered in agents/tool_safety.py's TOOL_REGISTRY (CT-2.2.1) and wrapped
with `@live_tool`, so they refuse to run while a replay sandbox is open.

`issue_refund` is the one with a real-world side effect. In the toy pipeline
that effect is made observable: every live refund is appended to
`_REFUND_LEDGER`, a stand-in for "money left the company". The CT-2.2.3
tests assert this ledger never grows during a replay.

The agent's own decision logic (`call_tool`: which tool, which args) is
separated from the tool backend (`tools=`), so the causal engine can replay
the exact same decision logic against the mock-only backend in
causal_engine/sandbox.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Mapping, Optional, Union

from instrumentation.instrument import instrument
from tool_safety import live_tool

AGENT_ROLE = "tool_caller"

FIXTURE_TODAY = "2026-08-16"

_ORDER_TABLE = {
    "1042": {
        "order_id": "1042",
        "item": "blender",
        "order_date": "2026-08-06",
        "status": "delivered",
        "order_total": 49.99,
    },
    "1055": {
        "order_id": "1055",
        "item": "headphones",
        "order_date": "2026-07-27",
        "status": "delivered",
        "order_total": 89.99,
    },
    "1061": {
        "order_id": "1061",
        "item": "phone case",
        "order_date": "2026-08-14",
        "status": "delivered",
        "order_total": 19.99,
    },
    "1073": {
        "order_id": "1073",
        "item": "laptop",
        "order_date": "2026-06-01",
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
    """Raised when a mock tool is called with structurally invalid args."""


# --------------------------------------------------------------------------
# Pure helpers shared by the live tools and the replay sandbox's simulators.
# They read fixtures and validate/shape responses; none of them acts.
# Sharing them is what keeps a sandboxed call byte-identical to the live
# call's response (replay faithfulness), while the *action* stays live-only.
# --------------------------------------------------------------------------
def lookup_order(order_id) -> dict:
    order = _ORDER_TABLE.get(str(order_id))
    if order is None:
        raise OrderNotFoundError(f"No such order_id: {order_id!r}")
    return order


def order_status_response(order: dict) -> dict:
    return {
        "order_id": order["order_id"],
        "item": order["item"],
        "order_date": order["order_date"],
        "status": order["status"],
    }


def validate_refund_args(order_id, amount) -> dict:
    """Raise exactly what the live refund API would reject; return the order."""
    order = lookup_order(order_id)
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise ToolArgSchemaError(
            f"issue_refund expected numeric amount, got {type(amount).__name__}: {amount!r}"
        )
    return order


def refund_response(order: dict, amount: Union[int, float]) -> dict:
    return {
        "order_id": order["order_id"],
        "refund_amount": float(amount),
        "confirmation_id": f"MOCK-REFUND-{order['order_id']}",
        "status": "confirmed",
    }


# --------------------------------------------------------------------------
# The toy pipeline's "outside world". A live refund appends here; nothing
# else does. Stands in for the payment provider's books.
# --------------------------------------------------------------------------
_REFUND_LEDGER: list[dict] = []


def refunds_issued() -> list[dict]:
    """Copy of every refund the *live* tool has performed in this process."""
    return [dict(r) for r in _REFUND_LEDGER]


def reset_refund_ledger() -> None:
    _REFUND_LEDGER.clear()


# --------------------------------------------------------------------------
# Live tools (CT-2.2.1 inventory: get_order_status = read_only,
# issue_refund = write / irreversible). Blocked inside a replay sandbox.
# --------------------------------------------------------------------------
@live_tool("get_order_status")
def get_order_status(order_id: str) -> dict:
    return order_status_response(lookup_order(order_id))


@live_tool("issue_refund")
def issue_refund(order_id: str, amount: Union[int, float]) -> dict:
    order = validate_refund_args(order_id, amount)
    response = refund_response(order, amount)
    _REFUND_LEDGER.append(dict(response))  # <- the real-world side effect
    return response


ToolBackend = Mapping[str, Callable[..., dict]]

LIVE_TOOLS: dict[str, Callable[..., dict]] = {
    "get_order_status": get_order_status,
    "issue_refund": issue_refund,
}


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
    query_type = planner_output.get("query_type")
    if query_type == "refund":
        return "issue_refund"
    return "get_order_status"


def call_tool(
    planner_output: dict,
    order_amounts: Optional[dict] = None,
    force_order_id: Optional[str] = None,
    force_amount: Optional[Union[int, float, str]] = None,
    tools: Optional[ToolBackend] = None,
) -> ToolCallerOutput:
    """Decide which tool to call with which args, then call it on `tools`.

    `tools` defaults to LIVE_TOOLS (production). The causal engine passes
    the sandbox's mock-only backend instead (CT-2.2.2); the decision logic
    above the call is identical either way.
    """
    tools = LIVE_TOOLS if tools is None else tools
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
            result = tools["issue_refund"](call_order_id, amount)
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

    args = {"order_id": call_order_id}
    try:
        result = tools["get_order_status"](call_order_id)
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


def _extract_tool_calls(output: dict) -> list:
    """CT-1.2.4's `extract_tool_calls` hook for `@instrument`: pulls
    `Node.tool_calls` — {tool_name, args, mocked_result} — straight out of
    this agent's own plain-dict output shape, per
    CausalTrace_Data_Model.md §5, without the instrumentation module
    needing to know anything about tool_caller.py's internals."""
    return [
        {
            "tool_name": output["tool_name"],
            "args": output["args"],
            "mocked_result": output["result"],
        }
    ]


# --------------------------------------------------------------------------
# CT-1.2.4 — instrumented at the definition site. tool_caller is the one
# agent that always needs `extract_tool_calls` populated (it's the only
# node type that calls a mock tool), so this is the one instrument(...)
# call in the pass that isn't just `instrument(AGENT_ROLE, SCHEMA)`.
# --------------------------------------------------------------------------
def run_tool_caller(input_data: dict, tools: Optional[ToolBackend] = None) -> dict:
    """The tool_caller agent body, against any tool backend (undecorated).

    Production goes through `tool_caller_agent` (live tools, instrumented);
    the replay sandbox calls this with its mock-only backend.
    """
    result = call_tool(
        planner_output=input_data,
        order_amounts=input_data.get("order_amounts"),
        force_order_id=input_data.get("force_order_id"),
        force_amount=input_data.get("force_amount"),
        tools=tools,
    )
    return result.to_dict()


@instrument(AGENT_ROLE, TOOL_CALLER_OUTPUT_SCHEMA, extract_tool_calls=_extract_tool_calls)
def tool_caller_agent(input_data: dict) -> dict:
    return run_tool_caller(input_data, tools=LIVE_TOOLS)


if __name__ == "__main__":
    import json

    sample_planner_outputs = [
        {"query_type": "order_status", "order_id": "1042", "raw_query": "Where's my order #1042?"},
        {"query_type": "refund", "order_id": "1042", "raw_query": "Refund order #1042, I already confirmed eligibility."},
    ]
    for p in sample_planner_outputs:
        out = tool_caller_agent(p)
        print(json.dumps({"planner_output": p, "output": out}, indent=2))
