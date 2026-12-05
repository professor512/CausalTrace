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


class RunDetail(RunSummary):
    final_output: Optional[dict] = None
    nodes: list[dict]
    edges: list[dict]


class RunList(BaseModel):
    items: list[RunSummary]
    total: int
    limit: int
    offset: int