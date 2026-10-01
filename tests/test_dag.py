"""
Tests for CT-1.2.6 — building a NetworkX DAG from a captured Trace.
Runs the real pipeline under active_trace so the DAG is built from real
captured data, not hand-made fixtures.
"""
from __future__ import annotations

import copy
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import networkx as nx
import pytest

from pipeline import run_pipeline
from instrumentation.instrument import Trace, active_trace
from instrumentation.dag import (
    build_dag,
    downstream_of,
    find_node_by_role,
    node_ids_in_order,
)


def _traced(query: str, **kwargs) -> Trace:
    trace = Trace()
    with active_trace(trace):
        run_pipeline(query, **kwargs)
    return trace


GOLDEN_2 = "Can I return order #1042, a blender bought 10 days ago?"
GOLDEN_1 = "Where's my order #1042?"


def test_dag_shape_full_pipeline():
    trace = _traced(GOLDEN_2)
    dag = build_dag(trace)

    assert isinstance(dag, nx.DiGraph)
    assert dag.number_of_nodes() == 5
    assert dag.number_of_edges() == 4
    assert nx.is_directed_acyclic_graph(dag)
    assert dag.graph["run_id"] == trace.run_id


def test_dag_skips_agents_that_did_not_run():
    dag = build_dag(_traced(GOLDEN_1))  # no retriever on order-status
    roles = [dag.nodes[n]["agent_role"] for n in node_ids_in_order(dag)]
    assert roles == ["planner", "tool_caller", "critic", "executor"]
    assert dag.number_of_edges() == 3


def test_dag_is_a_single_linear_chain():
    dag = build_dag(_traced(GOLDEN_2))
    order = node_ids_in_order(dag)
    assert list(nx.topological_sort(dag)) == order
    assert nx.dag_longest_path(dag) == order
    for a, b in zip(order, order[1:]):
        assert dag.has_edge(a, b)
        assert dag.edges[a, b]["edge_type"] == "sequential"


def test_node_attributes_match_captured_calls():
    trace = _traced(GOLDEN_2)
    dag = build_dag(trace)
    for call in trace.calls:
        attrs = dag.nodes[call.node_id]
        assert attrs["agent_role"] == call.agent_role
        assert attrs["sequence_index"] == call.sequence_index
        assert attrs["input"] == call.input
        assert attrs["output"] == call.output
        assert attrs["expected_output_schema"] == call.expected_output_schema
        assert attrs["tool_calls"] == call.tool_calls
        assert attrs["parent_node_id"] == call.parent_node_id
        assert "node_id" not in attrs  # it's the graph key, not an attribute


def test_edge_ids_match_trace_edges():
    trace = _traced(GOLDEN_2)
    dag = build_dag(trace)
    for e in trace.edges:
        assert dag.edges[e.source_node_id, e.target_node_id]["edge_id"] == e.edge_id


def test_dict_input_gives_identical_graph():
    trace = _traced(GOLDEN_2)
    from_trace = build_dag(trace)
    from_dict = build_dag(trace.to_dict())
    assert set(from_trace.nodes) == set(from_dict.nodes)
    assert set(from_trace.edges) == set(from_dict.edges)
    assert from_trace.graph == from_dict.graph
    for n in from_trace.nodes:
        assert from_trace.nodes[n] == from_dict.nodes[n]


def test_build_dag_does_not_mutate_trace():
    trace = _traced(GOLDEN_2)
    before = copy.deepcopy(trace.to_dict())
    build_dag(trace)
    assert trace.to_dict() == before


def test_node_order_independent_of_dict_node_order():
    d = _traced(GOLDEN_2).to_dict()
    d["nodes"] = list(reversed(d["nodes"]))
    dag = build_dag(d)
    assert [dag.nodes[n]["sequence_index"] for n in dag.nodes] == [0, 1, 2, 3, 4]


def test_injected_failure_is_visible_in_dag_attributes():
    dag = build_dag(_traced(GOLDEN_1, force_order_id="1099"))
    tc = dag.nodes[find_node_by_role(dag, "tool_caller")]
    assert tc["input"]["force_order_id"] == "1099"
    assert tc["tool_calls"][0]["args"]["order_id"] == "1099"


def test_find_node_by_role():
    dag = build_dag(_traced(GOLDEN_1))
    assert find_node_by_role(dag, "planner") is not None
    assert find_node_by_role(dag, "retriever") is None


def test_downstream_of_returns_later_nodes_in_order():
    dag = build_dag(_traced(GOLDEN_2))
    order = node_ids_in_order(dag)
    assert downstream_of(dag, order[0]) == order[1:]
    assert downstream_of(dag, order[2]) == order[3:]
    assert downstream_of(dag, order[-1]) == []


def test_single_node_trace():
    trace = Trace()
    trace.record("planner", {"query": "x"}, {"ok": True})
    dag = build_dag(trace)
    assert dag.number_of_nodes() == 1
    assert dag.number_of_edges() == 0


def test_cycle_raises():
    d = _traced(GOLDEN_2).to_dict()
    first, last = d["nodes"][0]["node_id"], d["nodes"][-1]["node_id"]
    d["edges"].append(
        {"edge_id": "back", "run_id": d["run_id"], "source_node_id": last,
         "target_node_id": first, "edge_type": "sequential"}
    )
    with pytest.raises(ValueError, match="DAG"):
        build_dag(d)


def test_dangling_edge_raises():
    d = _traced(GOLDEN_2).to_dict()
    d["edges"][0]["target_node_id"] = "does-not-exist"
    with pytest.raises(ValueError, match="unknown node"):
        build_dag(d)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
