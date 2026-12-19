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
from app.schemas.student import (
    SignedUrlResponse,
    StudentCVMetadata,
    StudentCVResponse,
    StudentCVUploadResponse,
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
    """Student summary endpoint reflecting real persisted profile and CV state."""
    profile_row = await _get_student_profile_row(db, current_user.id)
    cv_storage_path = profile_row.get("cv_storage_path") if profile_row else None
    cv_uploaded = bool(cv_storage_path)
    cv_filename = profile_row.get("cv_filename") if profile_row and cv_uploaded else None
    cv_uploaded_at = profile_row.get("cv_uploaded_at") if profile_row and cv_uploaded else None
    has_full_name = len((current_user.full_name or "").strip()) >= 2

    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
        "stats": {
            "completed_assessments": 0,
            "pending_assessments": 0,
            "verified_skills": 0,
            "cv_uploaded": cv_uploaded,
        },
        "cv": {
            "uploaded": cv_uploaded,
            "filename": cv_filename,
            "uploaded_at": cv_uploaded_at,
        },
        "profile_completion": {
            "has_full_name": has_full_name,
            "has_cv": cv_uploaded,
            "completed_steps": int(has_full_name) + int(cv_uploaded),
            "total_steps": 2,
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


@router.get("/jobs", response_model=StudentJobListResponse)
async def list_student_published_jobs(
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentJobListResponse:
    """List published (open) jobs available to authenticated students."""
    return await list_published_jobs_for_students(db)


@router.get("/jobs/{job_id}", response_model=StudentJobResponse)
async def get_student_published_job(
    job_id: str,
    current_user: UserProfile = Depends(require_student),
    db: SupabaseClient = Depends(get_supabase_client),
) -> StudentJobResponse:
    """Retrieve details of a single published (open) job for an authenticated student."""
    return await get_published_job_for_student(db, job_id)
