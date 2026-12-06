"""
Tool side-effect inventory + live-tool tripwire — CausalTrace (CT-2.2.1, CT-2.2.2)

Two things live here, both deliberately tiny and dependency-free so that the
live tools (agents/tool_caller.py) and the replay sandbox
(causal_engine/sandbox.py) can share them without importing each other:

1. TOOL_REGISTRY — the CT-2.2.1 inventory. Every tool the toy pipeline can
   call is declared once with its side-effect class. "Even mocked ones": in
   the toy pipeline both tools are fixture lookups, but each one stands in
   for a real API call, so each is classified by what the *real* call would
   do. Adding a tool to the pipeline without registering it here fails CI
   (tests/test_side_effect_safety.py), and the sandbox refuses unregistered
   tools — so the inventory can't silently go stale.

2. The tripwire. `@live_tool(name)` marks a function as the production
   implementation of a registered tool. While a replay sandbox is active
   (`sandbox_scope()`, entered by the causal engine), calling any live tool
   raises `LiveToolCallBlocked` *before its body runs*. This is the second,
   independent layer of the CT-2.2 guarantee:

     layer 1  (structural)  the causal engine is wired to a separate,
              mock-only tool implementation and never imports a live tool;
     layer 2  (runtime)     if anything still reaches a live tool during a
              replay — a custom agent registry, a future refactor, a stray
              import — the live tool refuses to run and the replay fails
              loudly instead of acting.

   Layer 2 is fail-closed: the guard is "is any sandbox open?", not "has
   someone set safe_mode=True?". There is no switch that turns it off from
   inside a replay.

Reads are blocked too, not only writes: during a replay *no* live tool call
happens at all. Read-only tools are still served — from the original trace's
recording or from the sandbox's simulator — which also keeps replays
deterministic (a live read could return different data than the original
run saw, and blame would leak onto whatever changed).
"""
from __future__ import annotations

import functools
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, Iterator, Optional, TypeVar

# ---------------------------------------------------------------------
# Side-effect classes
# ---------------------------------------------------------------------
READ_ONLY = "read_only"  # observes external state; changes nothing
WRITE = "write"          # changes external state (money, messages, records)

SIDE_EFFECT_CLASSES = (READ_ONLY, WRITE)


@dataclass(frozen=True)
class ToolSpec:
    """One entry of the CT-2.2.1 inventory."""

    name: str
    side_effect: str          # READ_ONLY | WRITE
    reversible: bool          # can the real action be undone without a human?
    real_world_action: str    # what the production call would actually do
    toy_behavior: str         # what the toy pipeline's mock does today

    @property
    def has_side_effect(self) -> bool:
        return self.side_effect == WRITE

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "side_effect": self.side_effect,
            "reversible": self.reversible,
            "real_world_action": self.real_world_action,
            "toy_behavior": self.toy_behavior,
        }


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "get_order_status": ToolSpec(
        name="get_order_status",
        side_effect=READ_ONLY,
        reversible=True,
        real_world_action="GET from the order-management API",
        toy_behavior="looks the order up in tool_caller._ORDER_TABLE",
    ),
    "issue_refund": ToolSpec(
        name="issue_refund",
        side_effect=WRITE,
        reversible=False,
        real_world_action="POST a refund to the payment provider: moves money to the customer",
        toy_behavior="validates args, appends to tool_caller's refund ledger, returns a confirmation",
    ),
}


def tool_spec(name: str) -> ToolSpec:
    try:
        return TOOL_REGISTRY[name]
    except KeyError:
        raise UnregisteredToolError(
            f"tool {name!r} is not in TOOL_REGISTRY (agents/tool_safety.py); "
            "classify its side effects there before the pipeline may call it"
        ) from None


# ---------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------
class ToolSafetyError(RuntimeError):
    """Base class for every CT-2.2 safety violation."""


class LiveToolCallBlocked(ToolSafetyError):
    """A live (production) tool was called while a replay sandbox is open."""


class UnregisteredToolError(ToolSafetyError, LookupError):
    """A tool was used that has no entry in TOOL_REGISTRY."""


# ---------------------------------------------------------------------
# Sandbox scope (the tripwire's state)
# ---------------------------------------------------------------------
# A depth counter rather than a bool so nested scopes (a corrector running
# inside a replay) unwind correctly. ContextVar, like instrumentation's
# active_trace, so threads/async tasks each see their own scope.
_sandbox_depth: ContextVar[int] = ContextVar("causaltrace_sandbox_depth", default=0)

# Every blocked attempt, in order. Lets tests (and an incident review)
# prove not just that a live call failed but that it was *attempted*.
_blocked_attempts: list[dict] = []

# How many times each live tool body has actually executed in this process.
# CT-2.2.3's tests snapshot this before a replay and require it unchanged
# after: "no live call happened", not merely "no visible effect".
_live_executions: Counter = Counter()


def sandbox_active() -> bool:
    return _sandbox_depth.get() > 0


@contextmanager
def sandbox_scope() -> Iterator[None]:
    """While open, every `@live_tool` function refuses to run."""
    token = _sandbox_depth.set(_sandbox_depth.get() + 1)
    try:
        yield
    finally:
        _sandbox_depth.reset(token)


def blocked_attempts() -> list[dict]:
    return list(_blocked_attempts)


def clear_blocked_attempts() -> None:
    _blocked_attempts.clear()


def live_execution_counts() -> dict[str, int]:
    return dict(_live_executions)


F = TypeVar("F", bound=Callable)


def live_tool(name: str) -> Callable[[F], F]:
    """Mark `fn` as the production implementation of registered tool `name`.

    The tool must already be in TOOL_REGISTRY (checked at import time, so an
    unclassified tool can't even be defined). Inside `sandbox_scope()` the
    wrapped function raises `LiveToolCallBlocked` without executing.
    """
    spec = tool_spec(name)

    def decorate(fn: F) -> F:
        @functools.wraps(fn)
        def guarded(*args, **kwargs):
            if sandbox_active():
                _blocked_attempts.append(
                    {"tool_name": name, "side_effect": spec.side_effect, "args": args, "kwargs": kwargs}
                )
                raise LiveToolCallBlocked(
                    f"live tool {name!r} ({spec.side_effect}) called inside a replay sandbox; "
                    "replay must use the mock-only tools in causal_engine/sandbox.py"
                )
            _live_executions[name] += 1
            return fn(*args, **kwargs)

        guarded.__causaltrace_live_tool__ = spec  # type: ignore[attr-defined]
        return guarded  # type: ignore[return-value]

    return decorate


def live_tool_spec(fn: Callable) -> Optional[ToolSpec]:
    """The ToolSpec of a `@live_tool` function, or None if it isn't one."""
    return getattr(fn, "__causaltrace_live_tool__", None)
