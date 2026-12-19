"""Assessments API namespace — Phase 2 AI-Powered Skill Self-Assessments."""

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, require_student
from app.core.config import settings
from app.db.supabase import SupabaseClient, get_supabase_client
from app.schemas.assessment import (
    ALLOWED_QUESTION_COUNTS,
    DEFAULT_QUESTION_COUNT,
    MAX_SELECTED_SKILLS,
    SELF_ASSESSMENT_EXPIRY_HOURS,
    AssessmentHistoryResponse,
    AssessmentResultResponse,
    AssessmentSessionResponse,
    CreateSelfAssessmentRequest,
    SaveProgressRequest,
    SubmitAssessmentRequest,
)
from app.schemas.auth import UserProfile
from app.services.assessment_service import (
    create_self_assessment,
    get_self_assessment_result,
    get_self_assessment_session,
    list_self_assessments,
    save_self_assessment_progress,
    submit_self_assessment,
)

router = APIRouter(prefix="/assessments", tags=["Assessments"])


@router.get("/status")
async def assessments_status(
    current_user: UserProfile = Depends(get_current_user),
) -> dict:
    """Module readiness and configuration status for SkillProof assessments."""
    return {
        "module": "assessments",
        "ready": True,
        "self_assessment_enabled": True,
        "ai_configured": bool(settings.GEMINI_API_KEY.strip()),
        "allowed_question_counts": list(ALLOWED_QUESTION_COUNTS),
        "default_question_count": DEFAULT_QUESTION_COUNT,
        "max_selected_skills": MAX_SELECTED_SKILLS,
        "expiry_hours": SELF_ASSESSMENT_EXPIRY_HOURS,
        "requested_by": current_user.id,
    }


@router.post(
    "/self",
    response_model=AssessmentSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_self_assessment_endpoint(
    payload: CreateSelfAssessmentRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AssessmentSessionResponse:
    """Generate and persist a new untimed AI self-assessment from confirmed skills."""
    return await create_self_assessment(db, current_user.id, payload)


@router.get("/self", response_model=AssessmentHistoryResponse)
async def list_self_assessments_endpoint(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AssessmentHistoryResponse:
    """List the authenticated student's self-assessment history (newest first)."""
    return await list_self_assessments(db, current_user.id)


@router.get("/self/{assessment_id}", response_model=AssessmentSessionResponse)
async def get_self_assessment_endpoint(
    assessment_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AssessmentSessionResponse:
    """Fetch a sanitized self-assessment session (NO answer keys or explanations)."""
    return await get_self_assessment_session(db, assessment_id, current_user.id)


@router.put("/self/{assessment_id}/answers")
async def save_self_assessment_progress_endpoint(
    assessment_id: str,
    payload: SaveProgressRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Save in-progress answer drafts so progress survives refresh and logout/login."""
    return await save_self_assessment_progress(
        db, assessment_id, current_user.id, payload.answers
    )


@router.post("/self/{assessment_id}/submit", response_model=AssessmentResultResponse)
async def submit_self_assessment_endpoint(
    assessment_id: str,
    payload: SubmitAssessmentRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AssessmentResultResponse:
    """Submit and deterministically grade an in-progress self-assessment atomically."""
    return await submit_self_assessment(
        db, assessment_id, current_user.id, payload.answers
    )


@router.get("/self/{assessment_id}/result", response_model=AssessmentResultResponse)
async def get_self_assessment_result_endpoint(
    assessment_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AssessmentResultResponse:
    """Retrieve the full result report and explanations ONLY after submission."""
    return await get_self_assessment_result(db, assessment_id, current_user.id)
