"""
Downstream re-execution — CausalTrace causal engine (CT-2.1.3)

Given a recorded trace and one `Intervention` (CT-2.1.1), rebuild the run
as it would have gone had that node produced its corrected output:

    upstream of the node    reused verbatim from the trace (not re-run)
    the node itself         replaced by `intervention.corrected_output`
    downstream of the node  re-executed, in pipeline order, each stage's
                            input rebuilt from the *new* upstream outputs

Faithfulness rules (so a replay differs from the original in exactly one
place — the intervened node — and nothing else):

  * Inputs are built by `agents/stage_inputs.py`, the same pure builders
    `run_pipeline` uses (finding F8), and stage gating (does the retriever
    / tool_caller run?) uses the same predicates. If a corrected planner
    output flips `needs_policy_lookup`, the retriever runs in the replay
    even though it never ran originally — and vice versa.
  * Every *other* node's fault-injection hook is preserved: if the original
    critic ran with `truncate_fields`, the replayed critic does too. Only
    the intervened node is "fixed". Without this, correcting any upstream
    node would also silently remove downstream faults and blame would leak
    upstream.
  * Downstream agents come from an injectable registry
    (`default_agent_registry()`), whose `tool_caller` is bound to a
    mock-only `ReplaySandbox` seeded with the original trace's tool calls
    (CT-2.2.2). Every agent call runs with the live-tool tripwire armed, so
    even a custom registry that wires in a live tool fails loudly instead of
    acting. The sandbox's call ledger is returned on `ReplayedRun.sandbox`.

The replay is recorded as a brand-new `Trace` (fresh run_id) whose nodes
are the counterfactual run — what CT-2.4.2 persists and the dashboard's
actual-vs-corrected view (Screen 3) reads. The original trace is never
mutated.

`run_intervention()` at the bottom chains intervention -> re-execution ->
outcome comparison (CT-2.1.4) for one node: the unit CT-2.3.1 loops over.
"""
from __future__ import annotations

import copy
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.intervention import (  # noqa: E402
    Corrector,
    Intervention,
    NodeNotFoundError,
    TraceLike,
    as_trace_dict,
    default_agent_registry,
    get_node,
    outside_any_trace,
)
from causal_engine.outcome import OutcomeComparison, compare_outcome  # noqa: E402
from causal_engine.sandbox import ReplaySandbox  # noqa: E402
from instrumentation.instrument import Trace  # noqa: E402
from stage_inputs import (  # noqa: E402
    INJECTION_HOOKS,
    build_critic_input,
    build_executor_input,
    build_retriever_input,
    build_tool_caller_input,
    retriever_runs,
    tool_caller_runs,
)

AGENT_SEQUENCE = ("planner", "retriever", "tool_caller", "critic", "executor")


class MalformedTraceError(ValueError):
    """A trace that can't be replayed as recorded (CT-4.5.4). Raised before any
    correction runs, with every problem named, instead of a KeyError deep inside."""


def validate_trace(trace: TraceLike) -> dict:
    """Check the structure replay relies on; returns the trace dict.

    Each node needs a unique node_id and agent_role (a known role), a distinct
    sequence_index, an object `input`, and an `output` field (an object, or
    null for an agent that produced nothing). Edges may only connect nodes of
    the trace."""
    td = as_trace_dict(trace)
    nodes = td.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise MalformedTraceError("the trace has no nodes")
    problems: list[str] = []
    seen_ids, seen_roles, seen_seq = set(), set(), set()
    for i, n in enumerate(nodes):
        where = f"node {i}"
        if not isinstance(n, Mapping):
            problems.append(f"{where} is not an object")
            continue
        nid, role = n.get("node_id"), n.get("agent_role")
        where = f"node {i} ({role or '?'})"
        if not nid:
            problems.append(f"{where} has no node_id")
        elif nid in seen_ids:
            problems.append(f"{where} repeats node_id {nid}")
        seen_ids.add(nid)
        if role not in AGENT_SEQUENCE:
            problems.append(f"{where} has unknown agent_role {role!r} (known: {', '.join(AGENT_SEQUENCE)})")
        elif role in seen_roles:
            problems.append(f"{where} repeats agent_role {role!r}")
        seen_roles.add(role)
        seq = n.get("sequence_index")
        if not isinstance(seq, int) or isinstance(seq, bool):
            problems.append(f"{where} has no integer sequence_index")
        elif seq in seen_seq:
            problems.append(f"{where} repeats sequence_index {seq}")
        seen_seq.add(seq)
        if not isinstance(n.get("input"), Mapping):
            problems.append(f"{where} input is not an object")
        if "output" not in n:
            problems.append(f"{where} has no output field")
        elif n["output"] is not None and not isinstance(n["output"], Mapping):
            problems.append(f"{where} output is neither an object nor null")
    for e in td.get("edges") or []:
        if not isinstance(e, Mapping) or e.get("source_node_id") not in seen_ids or e.get("target_node_id") not in seen_ids:
            problems.append(f"edge {e!r} doesn't connect two nodes of this trace")
    if problems:
        raise MalformedTraceError("; ".join(problems[:8]) + (f"; +{len(problems) - 8} more" if len(problems) > 8 else ""))
    return td


class ReplayError(RuntimeError):
    """The trace and intervention can't be replayed (inconsistent input)."""


def role_schemas() -> dict:
    from critic import CRITIC_OUTPUT_SCHEMA
    from executor import EXECUTOR_OUTPUT_SCHEMA
    from planner import PLANNER_OUTPUT_SCHEMA
    from retriever import RETRIEVER_OUTPUT_SCHEMA
    from tool_caller import TOOL_CALLER_OUTPUT_SCHEMA

    return {
        "planner": PLANNER_OUTPUT_SCHEMA,
        "retriever": RETRIEVER_OUTPUT_SCHEMA,
        "tool_caller": TOOL_CALLER_OUTPUT_SCHEMA,
        "critic": CRITIC_OUTPUT_SCHEMA,
        "executor": EXECUTOR_OUTPUT_SCHEMA,
    }


def _tool_calls_of(role: str, output: dict) -> list:
    if role != "tool_caller":
        return []
    return [{"tool_name": output["tool_name"], "args": output["args"], "mocked_result": output["result"]}]


def extract_hooks(trace_dict: dict) -> dict:
    """Per-role injection hooks (and the order_amounts fixture override)
    exactly as recorded on the original nodes."""
    by_role = {n["agent_role"]: n for n in trace_dict["nodes"]}
    hooks: dict = {role: {} for role in AGENT_SEQUENCE}
    for role, keys in INJECTION_HOOKS.items():
        node = by_role.get(role)
        if node is None:
            continue
        for key in keys:
            if node["input"].get(key) is not None:
                hooks[role][key] = copy.deepcopy(node["input"][key])
    tool_node = by_role.get("tool_caller")
    if tool_node is not None and tool_node["input"].get("order_amounts") is not None:
        hooks["tool_caller"]["order_amounts"] = copy.deepcopy(tool_node["input"]["order_amounts"])
    return hooks


@dataclass
class ReplayedRun:
    """The counterfactual run produced by one intervention."""

    original_run_id: Optional[str]
    intervention: Intervention
    trace: Trace  # the counterfactual trace (new run_id)
    final_output: dict
    reused_roles: list = field(default_factory=list)
    reexecuted_roles: list = field(default_factory=list)
    skipped_roles: list = field(default_factory=list)
    sandbox: ReplaySandbox = field(default_factory=ReplaySandbox)

    def to_dict(self) -> dict:
        return {
            "original_run_id": self.original_run_id,
            "replay_run_id": self.trace.run_id,
            "intervention": self.intervention.to_dict(),
            "final_output": self.final_output,
            "reused_roles": self.reused_roles,
            "reexecuted_roles": self.reexecuted_roles,
            "skipped_roles": self.skipped_roles,
            "sandbox": self.sandbox.summary(),
            "trace": self.trace.to_dict(),
        }


def replay_from(
    trace: TraceLike,
    intervention: Intervention,
    *,
    agents: Optional[Mapping[str, Callable[..., dict]]] = None,
    llm_client: Any = None,
    sandbox: Optional[ReplaySandbox] = None,
) -> ReplayedRun:
    """Re-execute everything downstream of `intervention`'s node.

    `llm_client`: None (default) re-runs downstream agents on their
    deterministic path. Pass a client to replay an LLM-mode run in LLM
    mode (tool_caller has no LLM path and ignores it).

    `sandbox`: the mock-only tool backend. Default: a fresh
    `ReplaySandbox.from_trace(trace)`. It is armed around every agent call
    whether or not `agents` is the default registry.
    """
    td = as_trace_dict(trace)
    by_role = {n["agent_role"]: n for n in td["nodes"]}
    target = next((n for n in td["nodes"] if n["node_id"] == intervention.node_id), None)
    if target is None:
        raise NodeNotFoundError(f"intervention node {intervention.node_id} is not in this trace")
    if target["agent_role"] != intervention.agent_role:
        raise ReplayError(
            f"intervention says {intervention.agent_role!r} but node {intervention.node_id} "
            f"is a {target['agent_role']!r}"
        )
    if intervention.agent_role not in AGENT_SEQUENCE:
        raise ReplayError(f"unknown agent_role {intervention.agent_role!r}")

    sandbox = sandbox if sandbox is not None else ReplaySandbox.from_trace(td)
    agents = agents or default_agent_registry(sandbox)
    schemas = role_schemas()
    hooks = extract_hooks(td)
    t = AGENT_SEQUENCE.index(intervention.agent_role)

    cf = Trace()
    outs: dict = {}
    reused, reexecuted, skipped = [], [], []

    def call(role: str, input_data: dict) -> dict:
        fn = agents[role]
        # record explicitly below, never via decorators; tripwire armed
        with outside_any_trace(), sandbox.active():
            if llm_client is not None and role != "tool_caller":
                return fn(copy.deepcopy(input_data), llm_client=llm_client)
            return fn(copy.deepcopy(input_data))

    for i, role in enumerate(AGENT_SEQUENCE):
        if i < t:  # ---- upstream: reuse as recorded
            node = by_role.get(role)
            outs[role] = copy.deepcopy(node["output"]) if node else None
            if node is None:
                skipped.append(role)
                continue
            cf.record(
                role, copy.deepcopy(node["input"]), outs[role],
                expected_output_schema=node.get("expected_output_schema"),
                tool_calls=copy.deepcopy(node.get("tool_calls") or []),
                token_usage=node.get("token_usage"), model_used=node.get("model_used"),
            )
            reused.append(role)
            continue

        if i == t:  # ---- the intervened node
            outs[role] = copy.deepcopy(intervention.corrected_output)
            cf.record(
                role, copy.deepcopy(target["input"]), outs[role],
                expected_output_schema=target.get("expected_output_schema"),
                tool_calls=_tool_calls_of(role, outs[role]),
                token_usage=intervention.token_usage, model_used=intervention.model_used,
            )
            continue

        # ---- downstream: rebuild input from the new upstream outputs, re-run
        planner_out = outs["planner"]
        if role == "retriever":
            if not retriever_runs(planner_out):
                outs[role] = None
                skipped.append(role)
                continue
            input_data = build_retriever_input(planner_out, hooks["retriever"].get("force_policy_id"))
        elif role == "tool_caller":
            if not tool_caller_runs(planner_out):
                outs[role] = None
                skipped.append(role)
                continue
            h = hooks["tool_caller"]
            input_data = build_tool_caller_input(
                planner_out, h.get("order_amounts"), h.get("force_order_id"), h.get("force_amount")
            )
        elif role == "critic":
            input_data = build_critic_input(
                planner_out, outs["retriever"], outs["tool_caller"],
                hooks["critic"].get("truncate_fields"),
            )
        else:  # executor
            h = hooks["executor"]
            input_data = build_executor_input(
                planner_out, outs["retriever"], outs["tool_caller"], outs["critic"],
                h.get("force_decision"), h.get("drop_context_fields"),
            )

        outs[role] = call(role, input_data)
        cf.record(
            role, input_data, outs[role],
            expected_output_schema=schemas[role],
            tool_calls=_tool_calls_of(role, outs[role]),
        )
        reexecuted.append(role)

    return ReplayedRun(
        original_run_id=td.get("run_id"),
        intervention=intervention,
        trace=cf,
        final_output=outs["executor"],
        reused_roles=reused,
        reexecuted_roles=reexecuted,
        skipped_roles=skipped,
        sandbox=sandbox,
    )


# ---------------------------------------------------------------------
# One full single-node counterfactual test
# ---------------------------------------------------------------------
@dataclass
class InterventionResult:
    """Everything CT-2.3 needs from one node's counterfactual test."""

    intervention: Intervention
    replay: ReplayedRun
    outcome: OutcomeComparison

    @property
    def fixed(self) -> bool:
        return self.outcome.fixed

    def to_dict(self) -> dict:
        return {
            "node_id": self.intervention.node_id,
            "agent_role": self.intervention.agent_role,
            "intervention": self.intervention.to_dict(),
            "outcome": self.outcome.to_dict(),
            "replay": self.replay.to_dict(),
        }


def run_intervention(
    trace: TraceLike,
    node_ref: str,
    corrector: Corrector,
    test_case: Mapping[str, Any],
    *,
    agents: Optional[Mapping[str, Callable[..., dict]]] = None,
    llm_client: Any = None,
) -> InterventionResult:
    """Correct one node (by node_id or agent_role), replay downstream, and
    check whether the final output became correct under `test_case`'s
    correctness check (a dict with correctness_check_type / _spec — a
    `causal_engine.cases` entry or a `test_cases` row)."""
    td = as_trace_dict(trace)
    node = get_node(td, node_ref)
    executor_node = get_node(td, "executor")
    intervention = corrector.correct(node, td)
    replayed = replay_from(td, intervention, agents=agents, llm_client=llm_client)
    outcome = compare_outcome(executor_node["output"], replayed.final_output, test_case)
    return InterventionResult(intervention=intervention, replay=replayed, outcome=outcome)
