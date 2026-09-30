"""
NetworkX DAG builder — CausalTrace (CT-1.2.6)

Turns a captured `Trace` (instrumentation/instrument.py) into a
`networkx.DiGraph`:

    - one graph node per CapturedCall, keyed by its stable `node_id`
    - every other Node field (agent_role, sequence_index, input, output,
      expected_output_schema, tool_calls, token_usage, timestamps,
      latency_ms, model_used, parent_node_id) stored as node attributes
    - one directed edge per Edge row, with `edge_id` / `edge_type`
      attributes
    - graph-level attribute `run_id`

Accepts either a live `Trace` or the plain dict from `Trace.to_dict()`.
The dict form is deliberate: CT-1.3.4 (reload from Postgres by run_id)
can rebuild the same DAG from stored rows without needing a Trace object,
which is what makes the CT-1.3.5 round-trip test possible.

v1 topology is a fixed sequential chain (scope doc §4); nothing here
assumes that beyond validating the result really is a DAG.
"""

from __future__ import annotations

from typing import Any, List, Union

import networkx as nx

from instrumentation.instrument import Trace


def build_dag(trace: Union[Trace, dict]) -> nx.DiGraph:
    """Build a DiGraph from a Trace or a `Trace.to_dict()` dict.

    Raises ValueError if an edge references an unknown node, or if the
    resulting graph contains a cycle.
    """
    data: dict = trace if isinstance(trace, dict) else trace.to_dict()

    dag = nx.DiGraph(run_id=data["run_id"])

    # Insert in sequence order so iteration order == pipeline order.
    for node in sorted(data["nodes"], key=lambda n: n["sequence_index"]):
        attrs = {k: v for k, v in node.items() if k != "node_id"}
        dag.add_node(node["node_id"], **attrs)

    for edge in data["edges"]:
        src, tgt = edge["source_node_id"], edge["target_node_id"]
        if src not in dag or tgt not in dag:
            raise ValueError(
                f"edge {edge.get('edge_id')!r} references unknown node "
                f"({src!r} -> {tgt!r})"
            )
        dag.add_edge(
            src,
            tgt,
            edge_id=edge["edge_id"],
            edge_type=edge.get("edge_type", "sequential"),
        )

    if not nx.is_directed_acyclic_graph(dag):
        raise ValueError(f"trace {data['run_id']!r} does not form a DAG (cycle found)")

    return dag


def node_ids_in_order(dag: nx.DiGraph) -> List[str]:
    """Node IDs sorted by `sequence_index` (pipeline order)."""
    return sorted(dag.nodes, key=lambda n: dag.nodes[n]["sequence_index"])


def find_node_by_role(dag: nx.DiGraph, agent_role: str) -> Any:
    """node_id of the first node with this agent_role, or None."""
    for node_id in node_ids_in_order(dag):
        if dag.nodes[node_id]["agent_role"] == agent_role:
            return node_id
    return None


def downstream_of(dag: nx.DiGraph, node_id: str) -> List[str]:
    """All nodes reachable from `node_id`, in pipeline order. This is the
    set the causal engine re-executes after an intervention (CT-2.1.3)."""
    reachable = nx.descendants(dag, node_id)
    return [n for n in node_ids_in_order(dag) if n in reachable]
