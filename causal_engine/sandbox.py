"""
Replay sandbox — mock-only tool execution for the causal engine (CT-2.2.2)

Every tool call the causal engine causes — downstream re-execution
(replay.py), the reference oracle (intervention.ReferenceCorrector), and the
LLM corrector's tool grounding (llm_corrector.py) — goes through a
`ReplaySandbox`. The sandbox is a *separate implementation* of the tool
layer, not the live tools with a safe-mode flag (architecture §4.5):

    live tools      agents/tool_caller.py   get_order_status, issue_refund
                                            (@live_tool; production only)
    sandbox tools   this module             recordings + simulators
                                            (never call a live tool)

How a sandboxed call is answered, in order:
  1. Recording. If the original trace made the exact same call (same tool,
     canonically identical args) and it succeeded, the recorded response is
     returned. This is what a real deployment relies on: a refund
     confirmation can't be recomputed without performing the refund, but the
     original run already captured it.
  2. Simulator. Otherwise the tool's simulator answers: it runs the same
     argument validation and response shaping as the live tool (shared pure
     helpers in tool_caller.py), and stops short of the action. In the toy
     pipeline that means `issue_refund`'s simulator never touches the refund
     ledger.
  3. Neither. An unregistered tool (UnregisteredToolError) or a registered
     tool with no simulator (UnsandboxedToolError) fails closed. A new tool
     cannot be replayed until someone writes its simulator.

Sandboxed responses are deliberately identical to what the live tool would
have returned, including e.g. the refund confirmation_id format: downstream
agents must see the same world the original run saw, or the replay is no
longer a one-variable counterfactual. Provenance ("this was simulated, a
write was suppressed") is kept out-of-band in `ReplaySandbox.calls`, which
`ReplayedRun.to_dict()` exposes for CT-2.4.2 persistence and the dashboard.

While a sandbox is `.active()`, agents/tool_safety.py's tripwire is armed:
any live tool reached by any path raises LiveToolCallBlocked.
"""
from __future__ import annotations

import copy
import json
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

# Pure helpers only. This module must never import a @live_tool function,
# LIVE_TOOLS or tool_caller_agent — tests/test_side_effect_safety.py checks
# every causal_engine module's imports for that.
from tool_caller import (  # noqa: E402
    OrderNotFoundError,
    ToolArgSchemaError,
    lookup_order,
    order_status_response,
    refund_response,
    run_tool_caller,
    validate_refund_args,
)
from tool_safety import (  # noqa: E402
    WRITE,
    ToolSafetyError,
    UnregisteredToolError,
    sandbox_scope,
    tool_spec,
)

TOOL_ERRORS = (OrderNotFoundError, ToolArgSchemaError)

SOURCE_RECORDING = "recording"
SOURCE_SIMULATOR = "simulator"


class UnsandboxedToolError(ToolSafetyError):
    """A registered tool has no simulator, so it cannot be replayed safely."""


# ---------------------------------------------------------------------
# Simulators: same validation + response as the live tool, no action.
# ---------------------------------------------------------------------
def _simulate_get_order_status(args: dict) -> dict:
    return order_status_response(lookup_order(args.get("order_id")))


def _simulate_issue_refund(args: dict) -> dict:
    order = validate_refund_args(args.get("order_id"), args.get("amount"))
    return refund_response(order, args.get("amount"))  # no ledger write


SIMULATORS: dict[str, Callable[[dict], dict]] = {
    "get_order_status": _simulate_get_order_status,
    "issue_refund": _simulate_issue_refund,
}


def _canonical(tool_name: str, args: Mapping[str, Any]) -> str:
    # JSON, not dict equality: in Python True == 1, but a refund of `true`
    # and a refund of 1 are different calls.
    return json.dumps([tool_name, args], sort_keys=True, default=repr)


@dataclass(frozen=True)
class SandboxCall:
    """One tool call answered by the sandbox (the out-of-band provenance)."""

    tool_name: str
    args: dict
    side_effect: str
    source: str  # "recording" | "simulator"
    result: Optional[dict]
    error: Optional[str]

    @property
    def suppressed_side_effect(self) -> bool:
        """True when the live call would have changed the outside world."""
        return self.side_effect == WRITE and self.error is None

    def to_dict(self) -> dict:
        return {
            "tool_name": self.tool_name,
            "args": self.args,
            "side_effect": self.side_effect,
            "source": self.source,
            "result": self.result,
            "error": self.error,
            "suppressed_side_effect": self.suppressed_side_effect,
        }


class ReplaySandbox:
    """Mock-only tool backend + ledger of every call it answered."""

    def __init__(self, recordings: Optional[list[tuple[str, dict, dict]]] = None):
        self._recordings: dict[str, dict] = {}
        for tool_name, args, result in recordings or []:
            self._recordings.setdefault(_canonical(tool_name, args), copy.deepcopy(result))
        self.calls: list[SandboxCall] = []

    # ---- construction --------------------------------------------------
    @classmethod
    def from_trace(cls, trace: Any) -> "ReplaySandbox":
        """Recordings = every successful tool call in the original trace."""
        if trace is None:
            return cls()
        td = trace.to_dict() if hasattr(trace, "to_dict") and not isinstance(trace, Mapping) else trace
        recordings = []
        for node in td.get("nodes", []):
            if node.get("agent_role") != "tool_caller":
                continue
            out = node.get("output") or {}
            if out.get("error") is None and out.get("result") is not None:
                recordings.append((out["tool_name"], out["args"], out["result"]))
        return cls(recordings)

    # ---- execution -----------------------------------------------------
    def execute(self, tool_name: str, args: Mapping[str, Any]) -> dict:
        """Answer one tool call. Raises the tool's own errors
        (OrderNotFoundError / ToolArgSchemaError) exactly like the live tool,
        and ToolSafetyError subclasses for anything that can't be sandboxed."""
        spec = tool_spec(tool_name)  # UnregisteredToolError if unclassified
        args = copy.deepcopy(dict(args))

        recorded = self._recordings.get(_canonical(tool_name, args))
        if recorded is not None:
            result = copy.deepcopy(recorded)
            self._log(tool_name, args, spec.side_effect, SOURCE_RECORDING, result, None)
            return result

        simulator = SIMULATORS.get(tool_name)
        if simulator is None:
            raise UnsandboxedToolError(
                f"tool {tool_name!r} has no simulator in causal_engine/sandbox.py SIMULATORS; "
                "it cannot be replayed until one is written"
            )
        try:
            result = simulator(args)
        except TOOL_ERRORS as exc:
            self._log(tool_name, args, spec.side_effect, SOURCE_SIMULATOR, None, str(exc))
            raise
        self._log(tool_name, args, spec.side_effect, SOURCE_SIMULATOR, result, None)
        return copy.deepcopy(result)

    def execute_safe(self, tool_name: str, args: Mapping[str, Any]) -> tuple[Optional[dict], Optional[str]]:
        """(result, error) form, for the LLM corrector's grounding step."""
        try:
            return self.execute(tool_name, args), None
        except TOOL_ERRORS as exc:
            return None, str(exc)

    def as_tools(self) -> dict[str, Callable[..., dict]]:
        """A tool backend with the live tools' call signatures."""
        return {
            "get_order_status": lambda order_id: self.execute("get_order_status", {"order_id": order_id}),
            "issue_refund": lambda order_id, amount: self.execute(
                "issue_refund", {"order_id": order_id, "amount": amount}
            ),
        }

    @contextmanager
    def active(self) -> Iterator["ReplaySandbox"]:
        """Arm the live-tool tripwire for the duration of the block."""
        with sandbox_scope():
            yield self

    # ---- reporting -----------------------------------------------------
    def _log(self, tool_name, args, side_effect, source, result, error) -> None:
        self.calls.append(SandboxCall(tool_name, args, side_effect, source,
                                      copy.deepcopy(result), error))

    @property
    def suppressed_side_effects(self) -> list[SandboxCall]:
        return [c for c in self.calls if c.suppressed_side_effect]

    def summary(self) -> dict:
        return {
            "calls": [c.to_dict() for c in self.calls],
            "suppressed_side_effects": len(self.suppressed_side_effects),
        }


# ---------------------------------------------------------------------
# Sandboxed agents
# ---------------------------------------------------------------------
def sandboxed_tool_caller(sandbox: ReplaySandbox) -> Callable[[dict], dict]:
    """The tool_caller agent's own decision logic, wired to `sandbox`'s
    mock-only backend. Not instrumented: replay records nodes explicitly."""

    def tool_caller_sandboxed(input_data: dict) -> dict:
        return run_tool_caller(input_data, tools=sandbox.as_tools())

    tool_caller_sandboxed.sandbox = sandbox  # type: ignore[attr-defined]
    return tool_caller_sandboxed


def sandboxed_agent_registry(sandbox: Optional[ReplaySandbox] = None) -> dict:
    """role -> callable, with tool_caller bound to a sandbox. The only agent
    registry the causal engine builds; there is no live variant here."""
    from critic import critic_agent
    from executor import executor_agent
    from planner import planner_agent
    from retriever import retriever_agent

    return {
        "planner": planner_agent,
        "retriever": retriever_agent,
        "tool_caller": sandboxed_tool_caller(sandbox if sandbox is not None else ReplaySandbox()),
        "critic": critic_agent,
        "executor": executor_agent,
    }


__all__ = [
    "ReplaySandbox",
    "SandboxCall",
    "SIMULATORS",
    "UnsandboxedToolError",
    "UnregisteredToolError",
    "sandboxed_agent_registry",
    "sandboxed_tool_caller",
]
