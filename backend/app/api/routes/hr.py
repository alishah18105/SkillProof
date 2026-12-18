"""HR module API namespace (owned by HR Module developer)."""

from fastapi import APIRouter, Depends

from app.api.deps import require_hr
from app.schemas.auth import UserProfile

router = APIRouter(prefix="/hr", tags=["HR Module"])


@router.get("/dashboard/summary")
async def get_hr_dashboard_summary(
    current_user: UserProfile = Depends(require_hr),
) -> dict:
    """Placeholder summary endpoint proving HR RBAC enforcement."""
    return {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "role": current_user.role,
        },
        "stats": {
            "active_jobs": 0,
            "total_applicants": 0,
            "assessments_completed": 0,
            "shortlisted_candidates": 0,
        },
        "message": "HR module foundation ready. Extend this router independently.",
    }
