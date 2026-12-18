"""Assessments API namespace (owned by AI & Assessment Engine developer)."""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.schemas.auth import UserProfile

router = APIRouter(prefix="/assessments", tags=["Assessments"])


@router.get("/status")
async def assessments_status(
    current_user: UserProfile = Depends(get_current_user),
) -> dict:
    """Foundation endpoint for future assessment workflows."""
    return {
        "module": "assessments",
        "ready": False,
        "requested_by": current_user.id,
        "message": "Assessment engine will be implemented in a subsequent phase.",
    }
