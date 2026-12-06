"""
SQLAlchemy models — CausalTrace (CT-1.3.2, extended in CT-1.7.2)

These mirror `api/db/schema.sql` (CT-1.3.1), `api/db/schema_phase2.sql`
(CT-1.7.2) and `api/db/schema_phase3.sql` (CT-3.1.7), which are the SOURCE
OF TRUTH for the database. The models exist
so Python code can read/write rows; they are not used to create the
production schema (no `create_all`). A test (`tests/test_db_models.py`)
compares these columns against the live database so the two cannot silently
drift apart.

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
    Float,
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
TEST_CASE_CATEGORIES = ("golden", "injected_failure")
CORRECTNESS_CHECK_TYPES = ("exact_match", "schema_valid", "contains_keyword", "custom_fn")
CORRECTORS = ("reference", "llm", "manual")
VERDICTS = ("not_failed", "root_cause", "joint_cause", "unattributed", "inconclusive")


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
    test_case_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("test_cases.test_case_id", name="runs_test_case_fk"),
    )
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


class TestCase(Base):
    """Definition of 'correct' + how to re-run a scenario (data model §3; CT-1.7.2)."""

    __test__ = False  # not a pytest test class
    __tablename__ = "test_cases"

    test_case_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    failure_type: Mapped[Optional[str]] = mapped_column(Text)
    query: Mapped[str] = mapped_column(Text, nullable=False)  # F6
    pipeline_kwargs: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")  # F6
    )
    correctness_check_type: Mapped[str] = mapped_column(Text, nullable=False)
    correctness_check_spec: Mapped[dict] = mapped_column(JSONB, nullable=False)
    expected_output: Mapped[Optional[dict]] = mapped_column(JSONB(none_as_null=True))
    ground_truth_blamed_node_role: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("name"),
        CheckConstraint(_in("category", TEST_CASE_CATEGORIES), name="test_cases_category_check"),
        CheckConstraint(
            f"failure_type IS NULL OR {_in('failure_type', FAILURE_TYPES)}",
            name="test_cases_failure_type_check",
        ),
        CheckConstraint(
            _in("correctness_check_type", CORRECTNESS_CHECK_TYPES),
            name="test_cases_correctness_check_type_check",
        ),
        CheckConstraint(
            f"ground_truth_blamed_node_role IS NULL OR {_in('ground_truth_blamed_node_role', AGENT_ROLES)}",
            name="test_cases_blamed_role_check",
        ),
        CheckConstraint(
            "(category = 'golden') = (failure_type IS NULL)", name="test_cases_category_failure_check"
        ),
    )


class ReplayResult(Base):
    """One single-node intervention outcome (data model §8; written in Phase 2)."""

    __tablename__ = "replay_results"

    replay_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    replay_batch_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    corrected_output: Mapped[dict] = mapped_column(JSONB, nullable=False)
    outcome_after_intervention: Mapped[bool] = mapped_column(Boolean, nullable=False)
    blame_score: Mapped[float] = mapped_column(Float, nullable=False)
    replayed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    model_used: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "node_id"], ["nodes.run_id", "nodes.node_id"], ondelete="CASCADE"
        ),
        # CT-2.4.2: the batch must belong to the same run
        ForeignKeyConstraint(
            ["run_id", "replay_batch_id"],
            ["replay_batches.run_id", "replay_batches.replay_batch_id"],
            ondelete="CASCADE",
            name="replay_results_batch_fk",
        ),
        UniqueConstraint("replay_batch_id", "node_id"),
        Index("idx_replay_run_batch", "run_id", "replay_batch_id"),
        Index("idx_replay_node", "node_id"),
    )

class ReplayBatch(Base):
    """One replay call over a run: verdict + full blame report (CT-2.4.2)."""

    __tablename__ = "replay_batches"

    replay_batch_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), nullable=False
    )
    test_case_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("test_cases.test_case_id")
    )
    corrector: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[Optional[str]] = mapped_column(Text)
    trials_per_node: Mapped[int] = mapped_column(Integer, nullable=False)
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    original_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    primary_root_cause: Mapped[Optional[str]] = mapped_column(Text)
    root_causes: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    report: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[str] = mapped_column(Text, nullable=False, server_default="unknown")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint(_in("corrector", CORRECTORS), name="replay_batches_corrector_check"),
        CheckConstraint("trials_per_node >= 1", name="replay_batches_trials_per_node_check"),
        CheckConstraint(_in("verdict", VERDICTS), name="replay_batches_verdict_check"),
        CheckConstraint(
            f"primary_root_cause IS NULL OR {_in('primary_root_cause', AGENT_ROLES)}",
            name="replay_batches_primary_root_cause_check",
        ),
        CheckConstraint(
            "jsonb_typeof(root_causes) = 'array'", name="replay_batches_root_causes_check"
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0", name="replay_batches_duration_ms_check"
        ),
        CheckConstraint(
            "(verdict IN ('root_cause', 'joint_cause')) = (primary_root_cause IS NOT NULL)",
            name="replay_batches_check",
        ),
        UniqueConstraint("run_id", "replay_batch_id"),
        Index("idx_replay_batches_run", "run_id", "started_at"),  # schema orders started_at DESC
    )


class ClassificationResult(Base):
    """Failure-type tag for one blamed node of a replay batch (data model §9; CT-3.1.7)."""

    __tablename__ = "classification_results"

    classification_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    replay_batch_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    predicted_failure_type: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    probabilities: Mapped[dict] = mapped_column(JSONB, nullable=False)
    features_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    classified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            _in("predicted_failure_type", FAILURE_TYPES),
            name="classification_results_predicted_failure_type_check",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="classification_results_confidence_check"
        ),
        CheckConstraint(
            "jsonb_typeof(probabilities) = 'object'", name="classification_results_probabilities_check"
        ),
        CheckConstraint(
            "jsonb_typeof(features_snapshot) = 'object'",
            name="classification_results_features_snapshot_check",
        ),
        ForeignKeyConstraint(
            ["run_id", "node_id"], ["nodes.run_id", "nodes.node_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["run_id", "replay_batch_id"],
            ["replay_batches.run_id", "replay_batches.replay_batch_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("replay_batch_id", "node_id"),
        Index("idx_classification_run_batch", "run_id", "replay_batch_id"),
        Index("idx_classification_type", "predicted_failure_type"),
    )


class Explanation(Base):
    """Grounded root-cause explanation of one replay batch (data model §10; CT-3.2.5)."""

    __tablename__ = "explanations"

    explanation_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("runs.run_id", ondelete="CASCADE"), nullable=False
    )
    replay_batch_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    claims: Mapped[list] = mapped_column(JSONB, nullable=False)
    referenced_fields: Mapped[list] = mapped_column(JSONB, nullable=False)
    facts: Mapped[dict] = mapped_column(JSONB, nullable=False)
    generator: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[Optional[str]] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    guardrail: Mapped[dict] = mapped_column(JSONB, nullable=False)
    token_usage: Mapped[Optional[dict]] = mapped_column(JSONB)
    flagged_unsupported: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'unknown'"))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Declared last: an attribute named `text` shadows sqlalchemy's text()
    # for the rest of the class body (the server_defaults above use it).
    text: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        CheckConstraint("length(text) > 0", name="explanations_text_check"),
        CheckConstraint("jsonb_typeof(claims) = 'array'", name="explanations_claims_check"),
        CheckConstraint(
            "jsonb_typeof(referenced_fields) = 'array'", name="explanations_referenced_fields_check"
        ),
        CheckConstraint("jsonb_typeof(facts) = 'object'", name="explanations_facts_check"),
        CheckConstraint(_in("generator", ("llm", "template")), name="explanations_generator_check"),
        CheckConstraint("jsonb_typeof(guardrail) = 'object'", name="explanations_guardrail_check"),
        ForeignKeyConstraint(
            ["run_id", "replay_batch_id"],
            ["replay_batches.run_id", "replay_batches.replay_batch_id"],
            ondelete="CASCADE",
        ),
        Index("idx_explanations_run", "run_id", "generated_at"),  # schema_phase3.sql orders it DESC
    )
