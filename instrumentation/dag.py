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


# ---------------------------------------------------------------------
# CT-1.2.7 — visual sanity-check helpers
# ---------------------------------------------------------------------
def render_dag_text(dag: nx.DiGraph) -> str:
    """Human-readable summary of a DAG: a one-line chain, then one line
    per node (pipeline order) with short id, latency, and tool name."""
    order = node_ids_in_order(dag)
    roles = [dag.nodes[n]["agent_role"] for n in order]

    lines = [f"run {dag.graph.get('run_id')}", " -> ".join(roles) if roles else "(empty)"]
    for n in order:
        a = dag.nodes[n]
        tools = [t["tool_name"] for t in a.get("tool_calls") or []]
        extra = f"  tools={tools}" if tools else ""
        lines.append(
            f"  [{a['sequence_index']}] {a['agent_role']:<12} "
            f"id={n[:8]}  latency={a.get('latency_ms')}ms{extra}"
        )
    lines.append(f"  nodes={dag.number_of_nodes()} edges={dag.number_of_edges()}")
    return "\n".join(lines)


def draw_dag(dag: nx.DiGraph, path: str) -> str:
    """Save a left-to-right PNG of the DAG to `path` (needs matplotlib,
    imported lazily so it stays an optional dev-only dependency)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    order = node_ids_in_order(dag)
    pos = {n: (i, 0) for i, n in enumerate(order)}
    labels = {n: dag.nodes[n]["agent_role"] for n in order}

    fig, ax = plt.subplots(figsize=(max(6, 2 * len(order)), 2.5))
    nx.draw(
        dag, pos, ax=ax, labels=labels, with_labels=True, node_size=2600,
        node_color="#dbeafe", font_size=8, arrows=True,
    )
    ax.set_title(f"run {dag.graph.get('run_id', '')[:8]}")
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path
