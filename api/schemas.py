from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

InjectableFailureType = Literal[
    "hallucinated_tool_arg", "schema_mismatch", "stale_retrieval", "context_truncation"
]
FailureTypeFilter = Literal[
    "hallucinated_tool_arg", "schema_mismatch", "stale_retrieval", "context_truncation", "other"
]
RunStatus = Literal["pending", "running", "completed", "failed"]
RunSort = Literal["started_at", "duration_ms"]  # CT-3.4.3: GET /runs ?sort=
SortOrder = Literal["asc", "desc"]


class RunCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # CT-1.7.3: `query` may be omitted when `test_case_name` supplies it.
    query: Optional[str] = Field(default=None, min_length=1, max_length=500)
    injected_failure_type: Optional[InjectableFailureType] = None
    use_llm: bool = False
    test_case_name: Optional[str] = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _query_or_test_case(self):
        if self.query is None and self.test_case_name is None:
            raise ValueError("either 'query' or 'test_case_name' is required")
        return self


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: str
    test_case_id: Optional[str] = None
    status: str
    is_correct: Optional[bool] = None
    injected_failure_type: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    created_by: str
    test_case_name: Optional[str] = None  # CT-3.4.1: joined from test_cases (None for ad-hoc runs)


class RunDetail(RunSummary):
    final_output: Optional[dict] = None
    nodes: list[dict]
    edges: list[dict]


class RunList(BaseModel):
    items: list[RunSummary]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------
# CT-5.6.1 — user feedback (chat page) and preset test cases
# ---------------------------------------------------------------------
class FeedbackCreate(BaseModel):
    """Body of POST /runs/{run_id}/feedback."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    verdict: Literal["correct", "wrong"]
    # what the answer should have been; required for "wrong"
    expected_answer: Optional[str] = Field(default=None, min_length=1, max_length=500)
    # exact: the whole answer must equal it; contains: the answer must contain it (case-insensitive)
    match: Literal["exact", "contains"] = "exact"

    @model_validator(mode="after")
    def _expected_for_wrong(self):
        if self.verdict == "wrong" and self.expected_answer is None:
            raise ValueError("expected_answer is required when verdict is 'wrong'")
        return self


class TestCaseSummary(BaseModel):
    __test__ = False  # not a pytest test class
    model_config = ConfigDict(from_attributes=True)

    test_case_id: str
    name: str
    category: str
    failure_type: Optional[str] = None
    query: str


class TestCaseList(BaseModel):
    __test__ = False
    items: list[TestCaseSummary]

# ---------------------------------------------------------------------
# CT-2.4.3 — counterfactual replay + blame scores
# ---------------------------------------------------------------------
CorrectorName = Literal["reference", "llm"]
Verdict = Literal["not_failed", "root_cause", "joint_cause", "unattributed", "inconclusive"]


class ReplayCreate(BaseModel):
    """Body of POST /runs/{run_id}/replay. Every field is optional."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    # reference = oracle baseline (offline, free); llm = the research method (needs GEMINI_API_KEY)
    corrector: CorrectorName = "reference"
    trials: int = Field(default=1, ge=1, le=5)
    # Needed only for runs created without a test case; must have the same query as the run.
    test_case_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    joint_fallback: bool = True
    # CT-3.1.7: tag blamed nodes with a predicted failure type (stored in classification_results)
    classify: bool = True


class NodeBlameOut(BaseModel):
    node_id: str
    agent_role: str
    blame: float
    sufficiency: float
    fixes: int
    breaks: int
    trials: int
    valid_trials: int
    changed: bool
    influence: float
    correction_failed: bool
    rank: Optional[int] = None
    corrected_output: Optional[dict] = None
    outcome_after_intervention: Optional[bool] = None
    replayed_final_output: Optional[dict] = None
    model_used: Optional[str] = None
    errors: list[str] = []
    # CT-4.1.5: {"reexecuted": [...], "skipped": [...], "outputs": {role: output}}; absent on pre-4.1 batches
    replayed_downstream: Optional[dict] = None
    replay_id: Optional[str] = None  # the replay_results row (None if the node was never tested)
    # CT-3.1.7: failure-type tag (blamed nodes only; None elsewhere or when not classified)
    predicted_failure_type: Optional[FailureTypeFilter] = None
    failure_type_confidence: Optional[float] = None
    failure_type_probabilities: Optional[dict[str, float]] = None
    classification_id: Optional[str] = None  # the classification_results row


class ReplayBatchSummary(BaseModel):
    replay_batch_id: str
    run_id: str
    test_case_name: Optional[str] = None
    corrector: str
    model_used: Optional[str] = None
    trials_per_node: int
    verdict: Verdict
    original_correct: bool
    primary_root_cause: Optional[str] = None
    root_causes: list[str]
    created_by: str
    started_at: datetime
    completed_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    failure_type: Optional[FailureTypeFilter] = None  # CT-3.1.7: primary root cause's predicted type
    classifier: Optional[str] = None                  # model version that produced the tags


class ReplayBatchDetail(ReplayBatchSummary):
    nodes: list[NodeBlameOut]
    contributors: list[str]
    tie: bool
    tie_break: Optional[str] = None
    joint: Optional[dict] = None
    cost: dict
    suppressed_side_effects: int


class ReplayBatchList(BaseModel):
    items: list[ReplayBatchSummary]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------
# CT-3.2.5 — explanations
# ---------------------------------------------------------------------
GeneratorName = Literal["llm", "template"]


class ExplainCreate(BaseModel):
    """Body of POST /runs/{run_id}/explain. Every field is optional."""

    model_config = ConfigDict(extra="forbid")

    # default: the run's newest replay batch
    replay_batch_id: Optional[str] = Field(default=None, min_length=36, max_length=36)
    # llm = explanation-tier Gemini model, guarded (needs GEMINI_API_KEY);
    # template = deterministic sentences from the same facts (offline)
    generator: GeneratorName = "llm"


class ExplanationClaim(BaseModel):
    text: str
    fields: list[str]  # fact ids this sentence relies on


class ExplanationOut(BaseModel):
    explanation_id: str
    run_id: str
    replay_batch_id: str
    text: str
    claims: list[ExplanationClaim]
    referenced_fields: list[str]
    facts: dict  # the fact sheet the generator was given (its only input)
    generator: GeneratorName
    model_used: Optional[str] = None
    prompt_version: str
    guardrail: dict  # passed, attempts, violations (of rejected attempts), fallback_reason
    token_usage: Optional[dict] = None
    flagged_unsupported: bool
    created_by: str
    generated_at: datetime


class ExplanationList(BaseModel):
    items: list[ExplanationOut]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------
# CT-4.1 — agent drill-down (Screen 3); shape documented in drilldown/view.py
# ---------------------------------------------------------------------
AgentRole = Literal["planner", "retriever", "tool_caller", "critic", "executor"]
DrilldownStatus = Literal["not_replayed", "not_tested", "correction_failed", "unchanged", "blamed",
                          "changed_not_blamed"]


class AgentDrilldown(BaseModel):
    run: dict
    replay: Optional[dict] = None          # the batch shown (newest by default); None before any replay
    agents: list[dict]                     # every agent of the run, for navigation
    role_order: list[str]
    agent: dict                            # role, node_id, input, harness_fields, output, tool_calls, metadata
    status: DrilldownStatus
    status_text: str
    blame: Optional[dict] = None
    compared_output: Optional[dict] = None  # what the corrected output is compared with
    comparison: Optional[Literal["recorded", "upstream_repaired"]] = None
    corrected_output: Optional[dict] = None
    correction_source: Optional[Literal["single", "joint"]] = None
    diff: list[dict]
    mechanism: Optional[dict] = None       # CT-4.1.4
    propagation: Optional[dict] = None     # CT-4.1.5
    fix: Optional[dict] = None             # CT-4.1.6
