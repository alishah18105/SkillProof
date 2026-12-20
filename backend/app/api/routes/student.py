"""Student module API namespace (owned by Student Module developer)."""

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.api.deps import require_student
from app.core.errors import AppError
from app.db.supabase import SupabaseClient, get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.job import StudentJobListResponse, StudentJobResponse
from app.schemas.job_assessment import (
    ApplyForJobRequest,
    ApplyForJobResponse,
    IntegrityEventRequest,
    JobAssessmentInstructionsResponse,
    JobAssessmentProgressRequest,
    JobAssessmentSessionResponse,
    JobAssessmentStudentResultResponse,
    JobAssessmentSubmitRequest,
    StudentApplicationsListResponse,
)
from app.schemas.skills import (
    ConfirmSkillsRequest,
    CVAnalyzeResponse,
    StudentSkillsResponse,
)
from app.schemas.student import (
    SignedUrlResponse,
    StudentCVMetadata,
    StudentCVResponse,
    StudentCVUploadResponse,
)
from app.services.assessment_service import list_self_assessments
from app.services.job_assessment_service import (
    apply_student_to_job,
    get_student_job_assessment_instructions,
    get_student_job_assessment_result,
    get_student_job_assessment_session,
    list_student_applications,
    record_integrity_event,
    save_student_job_assessment_progress,
    start_student_job_assessment,
    submit_student_job_assessment,
)
from app.services.job_service import (
    get_published_job_for_student,
    list_published_jobs_for_students,
)
from app.services.storage_service import (
    SupabaseStorageService,
    assert_owner_path,
    build_user_cv_path,
    get_storage_service,
    validate_cv_file,
)
from app.services.student_skills_service import (
    analyze_student_cv,
    confirm_student_skills,
    get_student_skills,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/student", tags=["Student Module"])


async def _get_student_profile_row(
    db: SupabaseClient, user_id: str
) -> Optional[dict]:
    return await db.select_one(
        "student_profiles",
        filters={"user_id": f"eq.{user_id}"},
        columns="user_id,cv_storage_path,cv_filename,cv_uploaded_at",
    )


@router.get("/dashboard/summary")
async def get_student_dashboard_summary(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Student summary endpoint reflecting real profile, CV, skills, and job match state."""
    profile_row = await _get_student_profile_row(db, current_user.id)
    cv_storage_path = profile_row.get("cv_storage_path") if profile_row else None
    cv_uploaded = bool(cv_storage_path)
    cv_filename = profile_row.get("cv_filename") if profile_row and cv_uploaded else None
    cv_uploaded_at = profile_row.get("cv_uploaded_at") if profile_row and cv_uploaded else None
    has_full_name = len((current_user.full_name or "").strip()) >= 2

    skills_data = await get_student_skills(db, current_user.id)
    confirmed_count = len(skills_data.confirmed_skills)
    skills_by_category: dict = {}
    for sk in skills_data.confirmed_skills:
        skills_by_category.setdefault(sk.category, []).append(sk.name)

    jobs_resp = await list_published_jobs_for_students(db, student_user_id=current_user.id)
    job_matches = [
        {
            "job_id": j.id,
            "title": j.title,
            "company_name": j.company_name,
            "match_percentage": j.match.match_percentage if j.match else None,
            "matched_skills": j.match.matched_skills if j.match else [],
            "missing_skills": j.match.missing_skills if j.match else [],
            "has_required_skills": j.match.has_required_skills if j.match else len(j.required_skills) > 0,
        }
        for j in jobs_resp.jobs
    ]
    if jobs_resp.has_confirmed_skills:
        job_matches.sort(
            key=lambda m: (m["match_percentage"] is None, -(m["match_percentage"] or 0))
        )

    latest = skills_data.latest_extraction
    try:
        sa_history = await list_self_assessments(db, current_user.id)
        completed_sa = [
            a for a in sa_history.assessments if a.status in ("submitted", "evaluated")
        ]
        in_progress_sa = [
            a for a in sa_history.assessments if a.status == "in_progress"
        ]
        latest_sa = sa_history.assessments[0] if sa_history.assessments else None
    except Exception:
        # Keep dashboard summary resilient if Phase 2 migration is not yet applied
        completed_sa = []
        in_progress_sa = []
        latest_sa = None

    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
        "stats": {
            "completed_assessments": len(completed_sa),
            "pending_assessments": len(in_progress_sa),
            "verified_skills": 0,  # Assessment-verified only (never CV/confirmed/self-assessment!)
            "confirmed_skills": confirmed_count,
            "available_jobs": len(jobs_resp.jobs),
            "cv_uploaded": cv_uploaded,
        },
        "self_assessments": {
            "completed": len(completed_sa),
            "in_progress": len(in_progress_sa),
            "latest": (
                {
                    "id": latest_sa.id,
                    "title": latest_sa.title,
                    "status": latest_sa.status,
                    "overall_score": latest_sa.overall_score,
                    "question_count": latest_sa.question_count,
                    "created_at": latest_sa.created_at.isoformat() if latest_sa.created_at else None,
                }
                if latest_sa
                else None
            ),
        },
        "cv": {
            "uploaded": cv_uploaded,
            "filename": cv_filename,
            "uploaded_at": cv_uploaded_at,
        },
        "cv_extraction": {
            "status": latest.status if latest else None,
            "extracted_at": latest.extracted_at if latest else None,
            "error_message": latest.error_message if latest and latest.status == "failed" else None,
            "extracted_skills_count": len(latest.extracted_payload.skills) if latest and latest.status == "succeeded" else 0,
        },
        "skills": {
            "has_confirmed_skills": confirmed_count > 0,
            "total_confirmed": confirmed_count,
            "total_unconfirmed": len(skills_data.unconfirmed_skills),
            "by_category": skills_by_category,
        },
        "job_matches": job_matches[:5],
        "profile_completion": {
            "has_full_name": has_full_name,
            "has_cv": cv_uploaded,
            "has_confirmed_skills": confirmed_count > 0,
            "completed_steps": int(has_full_name) + int(cv_uploaded) + int(confirmed_count > 0),
            "total_steps": 3,
        },
    }


@router.get("/cv", response_model=StudentCVResponse)
async def get_student_cv(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
    storage: SupabaseStorageService = Depends(get_storage_service),
) -> StudentCVResponse:
    """Retrieve the authenticated student's persisted CV metadata and a fresh signed URL."""
    row = await _get_student_profile_row(db, current_user.id)
    storage_path = row.get("cv_storage_path") if row else None
    if not storage_path:
        return StudentCVResponse(cv=None)

    assert_owner_path(storage_path, current_user.id)
    signed_url, ttl = await storage.create_signed_url(storage_path)
    return StudentCVResponse(
        cv=StudentCVMetadata(
            storage_path=storage_path,
            filename=row.get("cv_filename") or "cv",
            uploaded_at=row.get("cv_uploaded_at"),
            signed_url=signed_url,
            signed_url_expires_in=ttl,
        )
    )


@router.post(
    "/cv",
    response_model=StudentCVUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_student_cv(
    file: UploadFile = File(...),
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
    storage: SupabaseStorageService = Depends(get_storage_service),
) -> StudentCVUploadResponse:
    """Validate and upload a student CV to private Supabase Storage & persist metadata."""
    data = await file.read()
    sanitized_name, canonical_mime = validate_cv_file(
        filename=file.filename or "cv",
        content_type=file.content_type,
        data=data,
    )

    existing_row = await _get_student_profile_row(db, current_user.id)
    old_path = existing_row.get("cv_storage_path") if existing_row else None

    new_path = build_user_cv_path(current_user.id, sanitized_name)
    await storage.upload_object(new_path, data, canonical_mime)

    uploaded_at = datetime.now(timezone.utc)
    try:
        await db.upsert_one(
            "student_profiles",
            {
                "user_id": current_user.id,
                "cv_storage_path": new_path,
                "cv_filename": (file.filename or sanitized_name).strip()[:200],
                "cv_uploaded_at": uploaded_at.isoformat(),
            },
            on_conflict="user_id",
        )
    except Exception:
        # Roll back newly uploaded file if metadata persistence fails
        try:
            await storage.delete_object(new_path)
        except Exception as cleanup_exc:
            logger.warning("Failed to roll back uploaded CV %s: %s", new_path, cleanup_exc)
        raise

    # Best-effort cleanup of previous CV after DB metadata points to the new object
    if old_path and old_path != new_path:
        try:
            assert_owner_path(old_path, current_user.id)
            await storage.delete_object(old_path)
        except Exception as cleanup_exc:
            logger.warning("Failed to remove old CV %s: %s", old_path, cleanup_exc)

    signed_url, ttl = await storage.create_signed_url(new_path)
    return StudentCVUploadResponse(
        cv=StudentCVMetadata(
            storage_path=new_path,
            filename=(file.filename or sanitized_name).strip()[:200],
            uploaded_at=uploaded_at,
            signed_url=signed_url,
            signed_url_expires_in=ttl,
        ),
        message="CV uploaded securely to Supabase Storage.",
    )


@router.get("/cv/signed-url", response_model=SignedUrlResponse)
async def get_student_cv_signed_url(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
    storage: SupabaseStorageService = Depends(get_storage_service),
) -> SignedUrlResponse:
    """Issue a short-lived signed download URL strictly for the owning student's CV."""
    row = await _get_student_profile_row(db, current_user.id)
    storage_path = row.get("cv_storage_path") if row else None
    if not storage_path:
        raise AppError(
            message="No CV has been uploaded for this account.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="CV_NOT_FOUND",
        )

    assert_owner_path(storage_path, current_user.id)
    signed_url, ttl = await storage.create_signed_url(storage_path)
    return SignedUrlResponse(signed_url=signed_url, expires_in=ttl)


@router.delete("/cv", status_code=status.HTTP_200_OK)
async def delete_student_cv(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
    storage: SupabaseStorageService = Depends(get_storage_service),
) -> dict:
    """Delete the authenticated student's CV from Supabase Storage and clear metadata."""
    row = await _get_student_profile_row(db, current_user.id)
    storage_path = row.get("cv_storage_path") if row else None
    if not storage_path:
        raise AppError(
            message="No CV found to delete.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="CV_NOT_FOUND",
        )

    assert_owner_path(storage_path, current_user.id)
    await storage.delete_object(storage_path)
    await db.update(
        "student_profiles",
        filters={"user_id": f"eq.{current_user.id}"},
        payload={
            "cv_storage_path": None,
            "cv_filename": None,
            "cv_uploaded_at": None,
        },
    )
    return {"message": "CV deleted successfully."}


@router.post("/cv/analyze", response_model=CVAnalyzeResponse)
async def analyze_cv_endpoint(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
    storage: SupabaseStorageService = Depends(get_storage_service),
) -> CVAnalyzeResponse:
    """Extract text from the student's private CV and run Gemini skill extraction."""
    return await analyze_student_cv(db, storage, current_user.id)


@router.get("/skills", response_model=StudentSkillsResponse)
async def get_skills_endpoint(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentSkillsResponse:
    """Return the authenticated student's extracted and confirmed skills."""
    return await get_student_skills(db, current_user.id)


@router.put("/skills/confirm", response_model=StudentSkillsResponse)
async def confirm_skills_endpoint(
    payload: ConfirmSkillsRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentSkillsResponse:
    """Explicitly confirm, edit, add, or remove the student's skill list."""
    return await confirm_student_skills(db, current_user.id, payload.skills)


@router.get("/jobs", response_model=StudentJobListResponse)
async def list_student_published_jobs(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentJobListResponse:
    """List published (open) jobs with deterministic skill matching for confirmed skills."""
    return await list_published_jobs_for_students(db, student_user_id=current_user.id)


@router.get("/jobs/{job_id}", response_model=StudentJobResponse)
async def get_student_published_job(
    job_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentJobResponse:
    """Retrieve details and deterministic skill match for a single published job."""
    return await get_published_job_for_student(
        db, job_id, student_user_id=current_user.id
    )


# ---------------------------------------------------------------------------
# Phase 4: Student "My Applications" Tracking
# ---------------------------------------------------------------------------


@router.get("/applications", response_model=StudentApplicationsListResponse)
async def list_student_applications_endpoint(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentApplicationsListResponse:
    """Return all job applications owned by the authenticated student only."""
    return await list_student_applications(db, current_user.id)


# ---------------------------------------------------------------------------
# Phase 3: Student Job Applications & Job-Based Assessment Flow
# ---------------------------------------------------------------------------


@router.post(
    "/jobs/{job_id}/apply",
    response_model=ApplyForJobResponse,
    status_code=status.HTTP_201_CREATED,
)
async def apply_for_job_endpoint(
    job_id: str,
    payload: ApplyForJobRequest = ApplyForJobRequest(),
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> ApplyForJobResponse:
    """Create the applicant record immediately (does not consume the 1-attempt assessment)."""
    return await apply_student_to_job(
        db,
        job_id,
        current_user.id,
        use_saved_cv=payload.use_saved_cv,
    )


@router.get(
    "/jobs/{job_id}/assessment/instructions",
    response_model=JobAssessmentInstructionsResponse,
)
async def get_job_assessment_instructions_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobAssessmentInstructionsResponse:
    """Return assessment instructions, rules, and applicant eligibility before starting."""
    return await get_student_job_assessment_instructions(db, job_id, current_user.id)


@router.post(
    "/jobs/{job_id}/assessment/start",
    response_model=JobAssessmentSessionResponse,
)
async def start_job_assessment_endpoint(
    job_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobAssessmentSessionResponse:
    """Start (or resume if in-progress) the student's single 15-min, 30-MCQ job assessment."""
    return await start_student_job_assessment(db, job_id, current_user.id)


@router.get(
    "/job-assessments/{assessment_id}",
    response_model=JobAssessmentSessionResponse,
)
async def get_job_assessment_session_endpoint(
    assessment_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobAssessmentSessionResponse:
    """Resume an active job assessment attempt (never exposes answer keys)."""
    return await get_student_job_assessment_session(db, assessment_id, current_user.id)


@router.patch("/job-assessments/{assessment_id}/progress")
async def save_job_assessment_progress_endpoint(
    assessment_id: str,
    payload: JobAssessmentProgressRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Autosave in-progress answers with strict server-side timer enforcement."""
    return await save_student_job_assessment_progress(
        db, assessment_id, current_user.id, payload.answers
    )


@router.post(
    "/job-assessments/{assessment_id}/submit",
    response_model=JobAssessmentStudentResultResponse,
)
async def submit_job_assessment_endpoint(
    assessment_id: str,
    payload: JobAssessmentSubmitRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobAssessmentStudentResultResponse:
    """Submit a job assessment attempt and return non-leaking score summary."""
    return await submit_student_job_assessment(
        db, assessment_id, current_user.id, payload.answers
    )


@router.get(
    "/job-assessments/{assessment_id}/result",
    response_model=JobAssessmentStudentResultResponse,
)
async def get_job_assessment_result_endpoint(
    assessment_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> JobAssessmentStudentResultResponse:
    """Return marks/30, %, band, and completion message ONLY (no answer keys ever)."""
    return await get_student_job_assessment_result(db, assessment_id, current_user.id)


@router.post("/job-assessments/{assessment_id}/integrity-events")
async def record_integrity_event_endpoint(
    assessment_id: str,
    payload: IntegrityEventRequest,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> dict:
    """Log an advisory browser focus/fullscreen event without affecting scores."""
    return await record_integrity_event(db, assessment_id, current_user.id, payload)
