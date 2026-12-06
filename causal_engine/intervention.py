"""
Intervention interface — CausalTrace causal engine (CT-2.1.1)

An *intervention* answers: "what should this one node have output?" It is
the first half of a counterfactual replay; `causal_engine.replay` re-runs
everything downstream of it (CT-2.1.3) and `causal_engine.outcome` checks
whether the final answer became correct (CT-2.1.4).

    corrector = ReferenceCorrector()            # or LLMCorrector(client), ManualCorrector(out)
    node      = get_node(trace, "retriever")     # by agent_role or node_id
    iv        = corrector.correct(node, trace)   # -> Intervention

Every corrector returns the same frozen `Intervention`, and every corrected
output is validated against the node's recorded `expected_output_schema`
before it is returned (architecture §4: "never a free-form guess"). A
corrector that cannot produce a valid output raises `CorrectionError`; it
never returns something unvalidated.

Correctors shipped here:
    ManualCorrector     a human/dashboard supplies the substitute output
                        ("Replay with fix", Screen 2).
    ReferenceCorrector  re-runs the node's own agent on its recorded input
                        with the fault-injection hooks stripped. Deterministic
                        and free — but it is an *oracle* that only exists
                        because the toy pipeline's failures are injected. Use
                        it for CI and as the upper-bound baseline when
                        evaluating the LLM corrector, never as the research
                        result.
    LLMCorrector        (causal_engine.llm_corrector, CT-2.1.2) the real one.

v1 is one-node-at-a-time (scope §4). A multi-node intervention later is a
list of `Intervention`s fed to the replay engine — no change to this type.
"""
from __future__ import annotations

import copy
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Protocol, Union, runtime_checkable

import jsonschema

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.sandbox import ReplaySandbox, sandboxed_agent_registry  # noqa: E402
from instrumentation.instrument import active_trace  # noqa: E402
from stage_inputs import ALL_INJECTION_KEYS  # noqa: E402


class CorrectionError(RuntimeError):
    """A corrector could not produce a schema-valid substitute output."""


class NodeNotFoundError(LookupError):
    """The requested node is not in the trace (wrong id, or a skipped stage)."""


# ---------------------------------------------------------------------
# Trace helpers. The engine works on the plain trace dict that both
# `Trace.to_dict()` (in-memory) and `persistence.load_trace_dict()` (from
# Postgres) produce, so the same code replays a fresh run or a stored one.
# ---------------------------------------------------------------------
TraceLike = Union[Mapping[str, Any], Any]  # dict, or an instrumentation Trace


def as_trace_dict(trace: TraceLike) -> dict:
    if hasattr(trace, "to_dict") and not isinstance(trace, Mapping):
        return trace.to_dict()
    if not isinstance(trace, Mapping) or "nodes" not in trace:
        raise TypeError("expected a Trace or a trace dict with a 'nodes' list")
    return dict(trace)


def get_node(trace: TraceLike, node_ref: str) -> dict:
    """Find a node by `node_id` or, for convenience, by `agent_role`
    (unambiguous in v1's fixed sequential topology)."""
    nodes = as_trace_dict(trace)["nodes"]
    for n in nodes:
        if n["node_id"] == node_ref:
            return n
    for n in nodes:
        if n["agent_role"] == node_ref:
            return n
    roles = [n["agent_role"] for n in nodes]
    raise NodeNotFoundError(f"no node {node_ref!r} in trace (recorded roles: {roles})")


def outside_any_trace():
    """Context manager that hides any enclosing `active_trace`, so agents
    called by a corrector never self-record into the caller's trace."""
    return active_trace(None)  # type: ignore[arg-type]


def strip_injection_hooks(input_data: dict) -> dict:
    """The node's input as a fault-free run would have recorded it."""
    return {k: v for k, v in input_data.items() if k not in ALL_INJECTION_KEYS}


def validate_output(output: Any, schema: Optional[dict]) -> None:
    """Raise CorrectionError unless `output` satisfies `schema` (if any)."""
    if not isinstance(output, dict):
        raise CorrectionError(f"corrected output must be a JSON object, got {type(output).__name__}")
    if schema is None:
        return
    try:
        jsonschema.validate(output, schema)
    except jsonschema.ValidationError as exc:
        path = "/".join(str(p) for p in exc.absolute_path) or "<root>"
        raise CorrectionError(f"corrected output violates expected schema at {path}: {exc.message}") from exc


# ---------------------------------------------------------------------
# The interface
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class Intervention:
    """One node's substitute output, plus provenance.

    `model_used` is always a non-empty label (an LLM model name, or
    "reference:clean_rerun" / "manual") because `replay_results.model_used`
    is NOT NULL (CT-2.4.2 persists these).
    """

    node_id: str
    agent_role: str
    original_output: dict
    corrected_output: dict
    strategy: str  # "manual" | "reference" | "llm"
    model_used: str
    token_usage: Optional[dict] = None
    attempts: int = 1
    notes: str = ""

    @property
    def changed(self) -> bool:
        """False when the corrector judged the original output already right."""
        return self.corrected_output != self.original_output

    @property
    def changed_fields(self) -> list:
        keys = set(self.original_output) | set(self.corrected_output)
        return sorted(k for k in keys if self.original_output.get(k) != self.corrected_output.get(k))

    def to_dict(self) -> dict:
        return {
            "node_id": self.node_id,
            "agent_role": self.agent_role,
            "original_output": self.original_output,
            "corrected_output": self.corrected_output,
            "strategy": self.strategy,
            "model_used": self.model_used,
            "token_usage": self.token_usage,
            "attempts": self.attempts,
            "changed": self.changed,
            "changed_fields": self.changed_fields,
            "notes": self.notes,
        }


@runtime_checkable
class Corrector(Protocol):
    """Anything that can turn a recorded node into an `Intervention`.

    `trace` is passed so a corrector can read context outside the node (the
    original user query, upstream outputs). Implementations must not mutate
    `node` or `trace`, and must validate before returning.
    """

    strategy: str

    def correct(self, node: dict, trace: TraceLike) -> Intervention: ...


def _make(node: dict, corrected: dict, strategy: str, model_used: str, **kw) -> Intervention:
    validate_output(corrected, node.get("expected_output_schema"))
    return Intervention(
        node_id=node["node_id"],
        agent_role=node["agent_role"],
        original_output=copy.deepcopy(node["output"]),
        corrected_output=copy.deepcopy(corrected),
        strategy=strategy,
        model_used=model_used,
        **kw,
    )


@dataclass
class ManualCorrector:
    """Use a substitute output supplied by a person (or a test)."""

    corrected_output: dict
    notes: str = ""
    strategy: str = field(default="manual", init=False)

    def correct(self, node: dict, trace: TraceLike = None) -> Intervention:
        return _make(node, self.corrected_output, self.strategy, "manual", notes=self.notes)


def default_agent_registry(sandbox: Optional[ReplaySandbox] = None) -> dict:
    """role -> callable(input_dict) -> output_dict, deterministic path.

    The registry every corrector and the replay engine (CT-2.1.3) use. Its
    `tool_caller` is always bound to a mock-only `ReplaySandbox` (CT-2.2.2):
    the causal engine has no way to build a registry with live tools. Pass
    `sandbox` to share one (and its call ledger) with the caller.
    """
    return sandboxed_agent_registry(sandbox)


@dataclass
class ReferenceCorrector:
    """Oracle baseline: re-run the node's agent on its recorded input with
    every fault-injection hook removed. On an un-injected node this
    reproduces the original output (Intervention.changed is False)."""

    agents: Optional[Mapping[str, Callable[[dict], dict]]] = None
    strategy: str = field(default="reference", init=False)

    def correct(self, node: dict, trace: TraceLike = None) -> Intervention:
        # Re-running a tool_caller is a tool call: it goes through a sandbox
        # (recordings from `trace` when given), with the tripwire armed.
        sandbox = ReplaySandbox.from_trace(trace)
        agents = self.agents or default_agent_registry(sandbox)
        role = node["agent_role"]
        if role not in agents:
            raise CorrectionError(f"no agent registered for role {role!r}")
        clean_input = strip_injection_hooks(node["input"])
        removed = sorted(set(node["input"]) - set(clean_input))
        with outside_any_trace(), sandbox.active():
            corrected = agents[role](copy.deepcopy(clean_input))
        note = f"stripped hooks: {removed}" if removed else "no hooks on this node"
        return _make(node, corrected, self.strategy, "reference:clean_rerun", notes=note)
