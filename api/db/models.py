"""
SQLAlchemy models — CausalTrace (CT-1.3.2)

These mirror `api/db/schema.sql` (CT-1.3.1), which is the SOURCE OF TRUTH for
the database. The models exist so Python code can read/write rows; they are
not used to create the production schema (no `create_all`). A test
(`tests/test_db_models.py`) compares these columns against the live database
so the two cannot silently drift apart.

Design notes:
    * UUIDs are exposed as plain `str` (`as_uuid=False`) because the
      instrumentation layer (`Trace.to_dict()`) already uses string UUIDs.
    * Nullable JSONB columns use `none_as_null=True`, so Python `None` is
      stored as SQL NULL (what schema.sql documents for token_usage), not
      as the JSON value `null`.
    * There is deliberately NO `parent_node_id` on `Node` and no ORM
      `relationship()`s. `Edge` is the source of truth for structure; parent
      links are derived on load (see persistence.py). Persistence flushes
      runs -> nodes -> edges explicitly, so no relationship is needed for
      insert ordering.
    * CHECK/UNIQUE/INDEX definitions are repeated here for parity with
      schema.sql (useful if someone ever builds a scratch DB from metadata).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

RUN_STATUSES = ("pending", "running", "completed", "failed")
FAILURE_TYPES = (
    "hallucinated_tool_arg",
    "schema_mismatch",
    "stale_retrieval",
    "context_truncation",
    "other",
)
AGENT_ROLES = ("planner", "retriever", "tool_caller", "critic", "executor")
EDGE_TYPES = ("sequential", "branch", "parallel")


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


class Run(Base):
    """One end-to-end pipeline execution (data model §4)."""

    __tablename__ = "runs"

    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")
    )
    test_case_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    is_correct: Mapped[Optional[bool]] = mapped_column(Boolean)
    final_output: Mapped[Optional[dict]] = mapped_column(JSONB(none_as_null=True))
    injected_failure_type: Mapped[Optional[str]] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(Text, nullable=False, server_default="unknown")

    __table_args__ = (
        CheckConstraint(_in("status", RUN_STATUSES), name="runs_status_check"),
        CheckConstraint(
            f"injected_failure_type IS NULL OR {_in('injected_failure_type', FAILURE_TYPES)}",
            name="runs_injected_failure_type_check",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0", name="runs_duration_ms_check"
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="runs_completed_after_started_check",
        ),
        Index("idx_runs_status", "status"),
        Index("idx_runs_injected_failure_type", "injected_failure_type"),
        Index("idx_runs_started_at", "started_at"),  # schema.sql orders this DESC
    )


class Node(Base):
    """One agent call within a run (data model §5)."""

    __tablename__ = "nodes"

    node_id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_role: Mapped[str] = mapped_column(Text, nullable=False)
    sequence_index: Mapped[int] = mapped_column(Integer, nullable=False)
    input: Mapped[dict] = mapped_column(JSONB, nullable=False)
    output: Mapped[dict] = mapped_column(JSONB, nullable=False)
    expected_output_schema: Mapped[dict] = mapped_column(JSONB, nullable=False)
    tool_calls: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    token_usage: Mapped[Optional[dict]] = mapped_column(JSONB(none_as_null=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    model_used: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(_in("agent_role", AGENT_ROLES), name="nodes_agent_role_check"),
        CheckConstraint("sequence_index >= 0", name="nodes_sequence_index_check"),
        CheckConstraint("jsonb_typeof(tool_calls) = 'array'", name="nodes_tool_calls_check"),
        CheckConstraint("latency_ms >= 0", name="nodes_latency_ms_check"),
        CheckConstraint("completed_at >= started_at", name="nodes_completed_after_started_check"),
        UniqueConstraint("run_id", "sequence_index"),
        UniqueConstraint("run_id", "node_id"),
    )


class Edge(Base):
    """DAG structure: which node's output fed which node (data model §6)."""

    __tablename__ = "edges"

    edge_id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    source_node_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    target_node_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    edge_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="sequential"
    )

    __table_args__ = (
        CheckConstraint(_in("edge_type", EDGE_TYPES), name="edges_edge_type_check"),
        CheckConstraint("source_node_id <> target_node_id", name="edges_no_self_loop_check"),
        # both endpoints must be nodes of THIS run
        ForeignKeyConstraint(
            ["run_id", "source_node_id"],
            ["nodes.run_id", "nodes.node_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["run_id", "target_node_id"],
            ["nodes.run_id", "nodes.node_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("run_id", "source_node_id", "target_node_id"),
        Index("idx_edges_run_id", "run_id"),
        Index("idx_edges_target", "target_node_id"),
    )
