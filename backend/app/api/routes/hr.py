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
from app.services.job_service import (
    close_job,
    create_job,
    get_hr_dashboard_stats,
    get_hr_job,
    list_hr_jobs,
    publish_job,
    update_job,
)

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
