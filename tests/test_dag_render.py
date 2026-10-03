"""CT-1.2.7 — tests for the DAG visual sanity-check helpers."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from pipeline import run_pipeline
from instrumentation.instrument import Trace, active_trace
from instrumentation.dag import build_dag, draw_dag, render_dag_text


def _dag(query: str, **kwargs):
    trace = Trace()
    with active_trace(trace):
        run_pipeline(query, **kwargs)
    return build_dag(trace), trace


def test_render_text_shows_role_chain_in_order():
    dag, trace = _dag("Can I return order #1042, a blender bought 10 days ago?")
    text = render_dag_text(dag)
    assert "planner -> retriever -> tool_caller -> critic -> executor" in text
    assert f"run {trace.run_id}" in text
    assert "nodes=5 edges=4" in text


def test_render_text_has_one_line_per_node_and_shows_tools():
    dag, _ = _dag("Where's my order #1042?")
    text = render_dag_text(dag)
    for i in range(4):
        assert f"[{i}]" in text
    assert "get_order_status" in text


def test_render_text_skipped_agent_not_listed():
    dag, _ = _dag("Where's my order #1042?")
    assert "retriever" not in render_dag_text(dag)


def test_render_text_single_node():
    trace = Trace()
    trace.record("planner", {"query": "x"}, {"ok": True})
    text = render_dag_text(build_dag(trace))
    assert "nodes=1 edges=0" in text


def test_draw_dag_writes_png(tmp_path):
    pytest.importorskip("matplotlib")
    dag, _ = _dag("Can I return order #1042, a blender bought 10 days ago?")
    out = draw_dag(dag, str(tmp_path / "dag.png"))
    assert os.path.getsize(out) > 0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
