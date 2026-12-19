"""HR module API namespace (owned by HR Module developer)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import require_hr
from app.db.supabase import SupabaseClient, get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.job import (
    JobCreateRequest,
    JobListResponse,
    JobResponse,
    JobUpdateRequest,
)
from app.schemas.job_assessment import (
    ApplicantSortBy,
    ApplicantStatusUpdateRequest,
    HRApplicantCompareResponse,
    HRApplicantDetailResponse,
    HRApplicantsListResponse,
    JobTemplateResponse,
    ReplaceSingleQuestionAIRequest,
    TemplateQuestionsReplaceRequest,
)
from app.services.job_assessment_service import (
    approve_hr_job_template,
    compare_hr_applicants,
    generate_hr_job_template,
    get_hr_applicant_detail,
    get_hr_job_template,
    list_hr_applicants,
    replace_single_template_question_ai,
    save_hr_job_template_questions,
    unlock_draft_hr_job_template,
    update_hr_applicant_status,
)
from app.services.job_service import (
    archive_job,
    close_job,
    create_job,
    delete_job,
    get_hr_dashboard_stats,
    get_hr_job,
    list_hr_jobs,
    publish_job,
    reopen_job,
    update_job,
)
from app.services.storage_service import SupabaseStorageService, get_storage_service

router = APIRouter(prefix="/hr", tags=["HR Module"])


@router.get("/dashboard/summary")
async def get_hr_dashboard_summary(
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Return real job and applicant summary metrics for the authenticated HR user."""
    stats = await get_hr_dashboard_stats(db, current_user.id)
    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
        "stats": stats,
    }


@router.get("/jobs", response_model=JobListResponse)
async def list_jobs_endpoint(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobListResponse:
    """List jobs owned by the authenticated HR recruiter with real applicant counts."""
    return await list_hr_jobs(db, current_user.id, status_filter=status_filter)


@router.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Fetch a single job owned by the authenticated HR recruiter."""
    return await get_hr_job(db, job_id, current_user.id)


@router.post("/jobs", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def create_job_endpoint(
    payload: JobCreateRequest,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Create a new draft or published job owned by the authenticated HR recruiter."""
    return await create_job(db, current_user.id, payload)


@router.patch("/jobs/{job_id}", response_model=JobResponse)
async def update_job_endpoint(
    job_id: str,
    payload: JobUpdateRequest,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Update a job owned by the authenticated HR recruiter."""
    return await update_job(db, job_id, current_user.id, payload)


@router.post("/jobs/{job_id}/publish", response_model=JobResponse)
async def publish_job_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Publish a draft or closed job so it becomes visible to students."""
    return await publish_job(db, job_id, current_user.id)


@router.post("/jobs/{job_id}/close", response_model=JobResponse)
async def close_job_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Close an active job posting so it no longer appears as an open opportunity."""
    return await close_job(db, job_id, current_user.id)


@router.post("/jobs/{job_id}/reopen", response_model=JobResponse)
async def reopen_job_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Reopen a closed or archived job while preserving all applicants and assessments."""
    return await reopen_job(db, job_id, current_user.id)


@router.post("/jobs/{job_id}/archive", response_model=JobResponse)
async def archive_job_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobResponse:
    """Safely archive a job while preserving all applicant and assessment history."""
    return await archive_job(db, job_id, current_user.id)


@router.delete("/jobs/{job_id}")
async def delete_job_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Permanently delete a job only when it has no applicants, attempts, or locked template."""
    return await delete_job(db, job_id, current_user.id)


# ---------------------------------------------------------------------------
# Phase 3: HR Job Assessment Template Management
# ---------------------------------------------------------------------------


@router.get("/jobs/{job_id}/assessment-template", response_model=JobTemplateResponse)
async def get_job_template_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobTemplateResponse:
    """Get or initialize the 30-MCQ assessment template for an HR-owned job."""
    return await get_hr_job_template(db, job_id, current_user.id)


@router.post("/jobs/{job_id}/assessment-template/generate", response_model=JobTemplateResponse)
async def generate_job_template_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobTemplateResponse:
    """Generate 30 job-tailored MCQs via Gemini and store them in draft status."""
    return await generate_hr_job_template(db, job_id, current_user.id)


@router.put("/jobs/{job_id}/assessment-template/questions", response_model=JobTemplateResponse)
async def save_job_template_questions_endpoint(
    job_id: str,
    payload: TemplateQuestionsReplaceRequest,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobTemplateResponse:
    """Save HR edits, additions, or deletions (resets approved template to draft)."""
    return await save_hr_job_template_questions(db, job_id, current_user.id, payload.questions)


@router.post(
    "/jobs/{job_id}/assessment-template/replace-question-ai",
    response_model=JobTemplateResponse,
)
async def replace_template_question_ai_endpoint(
    job_id: str,
    payload: ReplaceSingleQuestionAIRequest,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobTemplateResponse:
    """Replace a single question inside the template using Gemini."""
    return await replace_single_template_question_ai(db, job_id, current_user.id, payload)


@router.post("/jobs/{job_id}/assessment-template/approve", response_model=JobTemplateResponse)
async def approve_job_template_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobTemplateResponse:
    """Approve a validated 30-MCQ assessment template so the job can be published."""
    return await approve_hr_job_template(db, job_id, current_user.id)


@router.post("/jobs/{job_id}/assessment-template/draft", response_model=JobTemplateResponse)
async def revert_job_template_to_draft_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobTemplateResponse:
    """Return an approved (unlocked) template to draft so HR can edit questions."""
    return await unlock_draft_hr_job_template(db, job_id, current_user.id)


# ---------------------------------------------------------------------------
# Phase 3: HR Applicants Dashboard, Comparison & Evaluation
# ---------------------------------------------------------------------------


@router.get("/applicants", response_model=HRApplicantsListResponse)
async def list_applicants_endpoint(
    job_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    result_band: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: ApplicantSortBy = Query(default="applied_desc"),
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> HRApplicantsListResponse:
    """List applicants across HR-owned jobs with filtering and sorting."""
    return await list_hr_applicants(
        db,
        current_user.id,
        job_id=job_id,
        status_filter=status_filter,
        result_band=result_band,
        search=search,
        sort_by=sort_by,
    )


@router.get("/applicants/compare", response_model=HRApplicantCompareResponse)
async def compare_applicants_endpoint(
    ids: str = Query(description="Comma-separated applicant UUIDs (2 to 4)"),
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> HRApplicantCompareResponse:
    """Compare 2 to 4 applicants across HR-owned jobs side by side."""
    applicant_ids = [x.strip() for x in ids.split(",") if x.strip()]
    return await compare_hr_applicants(db, current_user.id, applicant_ids)


@router.get("/applicants/{applicant_id}", response_model=HRApplicantDetailResponse)
async def get_applicant_detail_endpoint(
    applicant_id: str,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
    storage: SupabaseStorageService = Depends(get_storage_service),
) -> HRApplicantDetailResponse:
    """Fetch detailed candidate evaluation, integrity timeline, and HR-only question review."""
    return await get_hr_applicant_detail(db, applicant_id, current_user.id, storage=storage)


@router.patch("/applicants/{applicant_id}/status")
async def update_applicant_status_endpoint(
    applicant_id: str,
    payload: ApplicantStatusUpdateRequest,
    current_user: UserProfile = Depends(require_hr),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Update an applicant's HR recruitment decision independently of assessment score."""
    return await update_hr_applicant_status(db, applicant_id, current_user.id, payload.status)
