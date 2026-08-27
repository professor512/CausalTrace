"""
Instrumentation interface — CausalTrace toy pipeline (CT-1.2.1)

Role (per CausalTrace_System_Architecture.md §3 / CausalTrace_Data_Model.md §5):
    Wrap any agent call (any of the 5 toy-pipeline agents' `*_agent(input_data)`
    functions, or an ad-hoc call site) and capture per-call metadata — input,
    output, tool calls, token usage, timestamp, latency — into an in-memory
    record shaped 1:1 to the data model's `Node` entity, plus a `Trace`
    container that assigns stable node IDs and sequential parent/child links
    (`Edge` rows) as calls happen.

This file is CT-1.2.1's deliverable: the *interface* (decorator + context
manager) and the in-memory `Trace`/`CapturedCall` containers it writes into.
It intentionally does NOT:
    - populate real `token_usage`/`model_used`/`tool_calls` values for every
      agent (CT-1.2.2 — those come from small `extract_*` hooks an agent
      module supplies; today's toy agents are deterministic/rule-based, so
      most of these are `None`/`[]` until an LLM-backed path is wired in)
    - decorate the actual `agents/*.py` functions (CT-1.2.4 — integration)
    - persist anything to Postgres (CT-1.3.*)
    - build a NetworkX DAG object from a `Trace` (CT-1.2.6)
It exists so those tasks have a stable interface to build on rather than
inventing their own wrapping convention.

Design notes tying this to other project docs:
    - `CapturedCall` fields mirror `CausalTrace_Data_Model.md` §5's `Node`
      table (minus DB-only concerns like `node_id` PK typing) so persistence
      is a mechanical field-for-field mapping later, not a redesign.
    - `Trace.edges` mirrors §6's `Edge` table — one `sequential` edge per
      consecutive pair of recorded calls, matching v1's fixed 5-node
      sequential topology (scope doc §4 / architecture doc §9.4: don't
      generalize to branching yet, but don't paint the model into a corner
      either — `Edge` is still a first-class list, not an implicit pointer).
    - Architecture doc §3's constraint — "Instrumentation must be
      non-invasive to agent logic — wrapping, not rewriting" — is why the
      decorator changes nothing about a wrapped function's signature,
      return value, or behavior, and is a complete no-op when no trace is
      active. Every existing agent test (`tests/test_planner.py`,
      `tests/test_retriever.py`, etc.) keeps passing unmodified even after
      the real agents get decorated in CT-1.2.4, because calling them
      directly (outside a `with active_trace(...):` block) behaves exactly
      as it does today.
    - `expected_output_schema` is captured at instrumentation time (passed
      in by the caller, e.g. `PLANNER_OUTPUT_SCHEMA`), never invented later
      at replay time — this is what CT-2.1.2's schema-constrained
      "corrected substitute" generation will depend on.
"""

from __future__ import annotations

import functools
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, List, Optional


# ---------------------------------------------------------------------
# CapturedCall — one instrumented agent call. Shaped 1:1 to
# CausalTrace_Data_Model.md §5's `Node` entity.
# ---------------------------------------------------------------------
@dataclass
class CapturedCall:
    node_id: str
    run_id: str
    agent_role: str
    sequence_index: int
    input: dict
    output: dict
    expected_output_schema: Optional[dict]
    tool_calls: list
    token_usage: Optional[dict]
    started_at: str
    completed_at: str
    latency_ms: int
    model_used: Optional[str]
    parent_node_id: Optional[str]  # None for the first node recorded in a run

    def to_dict(self) -> dict:
        return {
            "node_id": self.node_id,
            "run_id": self.run_id,
            "agent_role": self.agent_role,
            "sequence_index": self.sequence_index,
            "input": self.input,
            "output": self.output,
            "expected_output_schema": self.expected_output_schema,
            "tool_calls": self.tool_calls,
            "token_usage": self.token_usage,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "latency_ms": self.latency_ms,
            "model_used": self.model_used,
            "parent_node_id": self.parent_node_id,
        }


# ---------------------------------------------------------------------
# Edge — mirrors CausalTrace_Data_Model.md §6's `Edge` entity. v1 only
# ever produces `sequential` edges (fixed 5-node chain); `edge_type` is
# still a real field so branching/parallel types slot in later without a
# schema change (data model §6's design note).
# ---------------------------------------------------------------------
@dataclass
class Edge:
    edge_id: str
    run_id: str
    source_node_id: str
    target_node_id: str
    edge_type: str = "sequential"

    def to_dict(self) -> dict:
        return {
            "edge_id": self.edge_id,
            "run_id": self.run_id,
            "source_node_id": self.source_node_id,
            "target_node_id": self.target_node_id,
            "edge_type": self.edge_type,
        }


# ---------------------------------------------------------------------
# Trace — in-memory accumulator for one pipeline run. This is the
# "somewhere for a decorator to write into." CT-1.2.3 ("assign stable
# node IDs and parent/child links to build the DAG structure in memory")
# and CT-1.2.6 ("build a NetworkX DAG object from a captured trace") sit
# on top of this container rather than reinventing it.
# ---------------------------------------------------------------------
class Trace:
    """Collects `CapturedCall`s (nodes) and `Edge`s for a single pipeline
    run, in call order. Node IDs are stable UUIDs assigned once, at
    record time — never recomputed or re-derived elsewhere, matching the
    data model's `node_id` design (§5: "globally unique... so it can be
    referenced directly from ReplayResult/ClassificationResult without a
    compound key")."""

    def __init__(self, run_id: Optional[str] = None):
        self.run_id = run_id or str(uuid.uuid4())
        self.calls: List[CapturedCall] = []
        self.edges: List[Edge] = []
        self._last_node_id: Optional[str] = None

    def record(
        self,
        agent_role: str,
        input_data: dict,
        output_data: dict,
        *,
        expected_output_schema: Optional[dict] = None,
        tool_calls: Optional[list] = None,
        token_usage: Optional[dict] = None,
        model_used: Optional[str] = None,
        started_at: Optional[str] = None,
        completed_at: Optional[str] = None,
        latency_ms: Optional[int] = None,
    ) -> CapturedCall:
        """Append one captured call to this trace. `sequence_index` is
        simply "how many calls have been recorded so far" — matches
        CausalTrace_Data_Model.md §5's "0-4 for v1's fixed sequential
        pipeline" for the golden path; conditionally-skipped agents (e.g.
        retriever on an order-status query) just don't get a call
        recorded, same as `agents/pipeline.py`'s `Step` list today.

        A `sequential` edge is added from the previously recorded node to
        this one (nothing on the very first call of a run) — this is the
        parent/child link CT-1.2.3 asks for, built incrementally as calls
        happen rather than reconstructed afterward.
        """
        node_id = str(uuid.uuid4())
        sequence_index = len(self.calls)

        call = CapturedCall(
            node_id=node_id,
            run_id=self.run_id,
            agent_role=agent_role,
            sequence_index=sequence_index,
            input=input_data,
            output=output_data,
            expected_output_schema=expected_output_schema,
            tool_calls=tool_calls if tool_calls is not None else [],
            token_usage=token_usage,
            started_at=started_at or datetime.now(timezone.utc).isoformat(),
            completed_at=completed_at or datetime.now(timezone.utc).isoformat(),
            latency_ms=latency_ms if latency_ms is not None else 0,
            model_used=model_used,
            parent_node_id=self._last_node_id,
        )
        self.calls.append(call)

        if self._last_node_id is not None:
            self.edges.append(
                Edge(
                    edge_id=str(uuid.uuid4()),
                    run_id=self.run_id,
                    source_node_id=self._last_node_id,
                    target_node_id=node_id,
                )
            )
        self._last_node_id = node_id
        return call

    def step(self, agent_role: str) -> Optional[CapturedCall]:
        """Convenience accessor mirroring `agents/pipeline.py`'s
        `PipelineRun.step()` — the `CapturedCall` for a given agent_role,
        or None if that agent was skipped/never recorded this run."""
        for c in self.calls:
            if c.agent_role == agent_role:
                return c
        return None

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "nodes": [c.to_dict() for c in self.calls],
            "edges": [e.to_dict() for e in self.edges],
        }


# ---------------------------------------------------------------------
# Active-trace context: a ContextVar so instrumented functions can find
# "the trace for this run" without every call site threading a `trace`
# argument through every function signature (that would be invasive —
# it would mean touching every agent's public interface). Anything
# called inside a `with active_trace(trace):` block — however deep in
# the call stack — is auto-recorded if it's wrapped with `@instrument`.
# ---------------------------------------------------------------------
_current_trace: ContextVar[Optional["Trace"]] = ContextVar(
    "_current_trace", default=None
)


class active_trace:
    """Context manager that makes `trace` the active trace for the
    duration of the `with` block.

    Usage:
        trace = Trace()
        with active_trace(trace):
            planner_out = planner_agent({"query": query})  # auto-recorded
            ...
        print(trace.to_dict())
    """

    def __init__(self, trace: Trace):
        self._trace = trace
        self._token = None

    def __enter__(self) -> Trace:
        self._token = _current_trace.set(self._trace)
        return self._trace

    def __exit__(self, exc_type, exc, tb) -> bool:
        _current_trace.reset(self._token)
        return False


def get_active_trace() -> Optional[Trace]:
    """Escape hatch for code that wants to check/record against the
    active trace without going through `@instrument` (e.g. the CLI
    tooling in CT-2.4.1)."""
    return _current_trace.get()


# ---------------------------------------------------------------------
# instrument — decorator factory. Wraps a plain dict-in/dict-out agent
# function (the interface every `agents/*.py` module already exposes,
# e.g. `planner_agent(input_data) -> dict`).
# ---------------------------------------------------------------------
def instrument(
    agent_role: str,
    output_schema: Optional[dict] = None,
    *,
    extract_tool_calls: Optional[Callable[[dict], list]] = None,
    extract_token_usage: Optional[Callable[[dict], Optional[dict]]] = None,
    extract_model_used: Optional[Callable[[dict], Optional[str]]] = None,
) -> Callable[[Callable[..., dict]], Callable[..., dict]]:
    """Decorator factory. `agent_fn` must accept `input_data: dict` as its
    first positional argument and return a plain `dict` — the exact shape
    every `*_agent()` function in `agents/` already has, per each of
    their own docstrings ("plain dict in, plain dict out ... so a
    decorator/context-manager can capture input/output verbatim").

    Args:
        agent_role: one of the fixed taxonomy in
            CausalTrace_Data_Model.md §5 (`planner`, `retriever`,
            `tool_caller`, `critic`, `executor`). Not validated against
            the enum here on purpose — instrumentation shouldn't import
            or depend on every agent module's internals; validation is a
            CT-1.3.* (schema/persistence) concern.
        output_schema: the agent's `*_OUTPUT_SCHEMA` JSON Schema constant
            (e.g. `PLANNER_OUTPUT_SCHEMA`), captured verbatim as
            `Node.expected_output_schema`.
        extract_tool_calls / extract_token_usage / extract_model_used:
            optional `output_dict -> value` callables, letting each agent
            module say how to pull that data out of its own output shape
            (e.g. tool_caller.py's `ToolCallerOutput.tool_calls`) without
            this module needing to know every agent's internal schema.
            Left `None`, the corresponding `Node` field is `[]`/`None` —
            correct default for v1's deterministic (non-LLM) agents.

    Non-invasiveness (architecture doc §3):
        - The wrapped function's signature, return value, and behavior
          are completely unchanged from the caller's point of view.
        - If no trace is active (no enclosing `with active_trace(...):`),
          the wrapper is a pure passthrough — no UUIDs generated, no
          timing recorded, nothing allocated beyond one `if` check. Every
          direct call in every existing agent module's own `__main__`
          block and every existing test file keeps working exactly as-is
          even after the real agent is decorated (CT-1.2.4).
    """

    def decorator(agent_fn: Callable[..., dict]) -> Callable[..., dict]:
        @functools.wraps(agent_fn)
        def wrapper(input_data: dict, *args: Any, **kwargs: Any) -> dict:
            trace = _current_trace.get()
            if trace is None:
                return agent_fn(input_data, *args, **kwargs)

            started_at = datetime.now(timezone.utc).isoformat()
            start_perf = time.perf_counter()
            output = agent_fn(input_data, *args, **kwargs)
            latency_ms = int((time.perf_counter() - start_perf) * 1000)
            completed_at = datetime.now(timezone.utc).isoformat()

            trace.record(
                agent_role=agent_role,
                input_data=input_data,
                output_data=output,
                expected_output_schema=output_schema,
                tool_calls=extract_tool_calls(output) if extract_tool_calls else None,
                token_usage=extract_token_usage(output) if extract_token_usage else None,
                model_used=extract_model_used(output) if extract_model_used else None,
                started_at=started_at,
                completed_at=completed_at,
                latency_ms=latency_ms,
            )
            return output

        return wrapper

    return decorator


# ---------------------------------------------------------------------
# instrumented_call — context-manager alternative to `@instrument`, for
# wrapping a call *site* directly rather than a function definition.
# Useful for ad-hoc calls, calls whose signature doesn't match the plain
# dict-in/dict-out shape, or one-off instrumentation without touching
# the agent module at all.
# ---------------------------------------------------------------------
class instrumented_call:
    """Usage:

        with instrumented_call(
            "retriever", input_data, expected_output_schema=RETRIEVER_OUTPUT_SCHEMA
        ) as call:
            output = retriever_agent(input_data)
            call.set_output(output)

    If the `with` block raises, nothing is recorded (an incomplete call
    isn't a valid `Node` — better to surface the exception than store a
    half-filled row). If no trace is active, this degrades to doing
    nothing but timing the block, same passthrough behavior as
    `@instrument`.
    """

    def __init__(
        self,
        agent_role: str,
        input_data: dict,
        *,
        expected_output_schema: Optional[dict] = None,
    ):
        self.agent_role = agent_role
        self.input_data = input_data
        self.expected_output_schema = expected_output_schema
        self.output_data: Optional[dict] = None
        self._tool_calls: Optional[list] = None
        self._token_usage: Optional[dict] = None
        self._model_used: Optional[str] = None
        self._started_at: Optional[str] = None
        self._start_perf: Optional[float] = None

    def set_output(
        self,
        output_data: dict,
        *,
        tool_calls: Optional[list] = None,
        token_usage: Optional[dict] = None,
        model_used: Optional[str] = None,
    ) -> None:
        self.output_data = output_data
        self._tool_calls = tool_calls
        self._token_usage = token_usage
        self._model_used = model_used

    def __enter__(self) -> "instrumented_call":
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._start_perf = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            return False  # propagate the exception; record nothing

        latency_ms = int((time.perf_counter() - self._start_perf) * 1000)
        trace = _current_trace.get()
        if trace is not None and self.output_data is not None:
            trace.record(
                agent_role=self.agent_role,
                input_data=self.input_data,
                output_data=self.output_data,
                expected_output_schema=self.expected_output_schema,
                tool_calls=self._tool_calls,
                token_usage=self._token_usage,
                model_used=self._model_used,
                started_at=self._started_at,
                completed_at=datetime.now(timezone.utc).isoformat(),
                latency_ms=latency_ms,
            )
        return False
