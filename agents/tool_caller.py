"""
Tool-caller agent — CausalTrace toy pipeline (CT-1.1.3, instrumented per CT-1.2.4)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Union

from instrumentation.instrument import instrument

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


def get_order_status(order_id: str) -> dict:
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
) -> ToolCallerOutput:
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
@instrument(AGENT_ROLE, TOOL_CALLER_OUTPUT_SCHEMA, extract_tool_calls=_extract_tool_calls)
def tool_caller_agent(input_data: dict) -> dict:
    result = call_tool(
        planner_output=input_data,
        order_amounts=input_data.get("order_amounts"),
        force_order_id=input_data.get("force_order_id"),
        force_amount=input_data.get("force_amount"),
    )
    return result.to_dict()


if __name__ == "__main__":
    import json

    sample_planner_outputs = [
        {"query_type": "order_status", "order_id": "1042", "raw_query": "Where's my order #1042?"},
        {"query_type": "refund", "order_id": "1042", "raw_query": "Refund order #1042, I already confirmed eligibility."},
    ]
    for p in sample_planner_outputs:
        out = tool_caller_agent(p)
        print(json.dumps({"planner_output": p, "output": out}, indent=2))
