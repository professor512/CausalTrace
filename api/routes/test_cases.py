"""GET /test-cases (CT-5.6.2): the stored scenarios, for the chat page's
suggestion chips. Feedback cases (one per judged ad-hoc run) are left out
unless include_feedback=true."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import require_api_key
from api.db.models import TestCase
from api.deps import get_session
from api.feedback import FEEDBACK_CASE_PREFIX
from api.schemas import TestCaseList, TestCaseSummary

router = APIRouter(prefix="/test-cases", tags=["test-cases"], dependencies=[Depends(require_api_key)])


@router.get("", response_model=TestCaseList)
def list_test_cases(include_feedback: bool = False, session: Session = Depends(get_session)):
    stmt = select(TestCase).order_by(TestCase.category, TestCase.name)
    if not include_feedback:
        stmt = stmt.where(TestCase.name.not_like(f"{FEEDBACK_CASE_PREFIX}%"))
    return TestCaseList(items=[TestCaseSummary.model_validate(c) for c in session.scalars(stmt)])
