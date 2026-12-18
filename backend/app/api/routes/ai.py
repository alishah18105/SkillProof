"""AI services API namespace (owned by AI & Assessment Engine developer)."""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import settings
from app.schemas.auth import UserProfile

router = APIRouter(prefix="/ai", tags=["AI Services"])


@router.get("/status")
async def ai_status(
    current_user: UserProfile = Depends(get_current_user),
) -> dict:
    """Foundation endpoint for future Gemini AI integrations."""
    return {
        "module": "ai_services",
        "provider": "gemini",
        "configured": bool(settings.GEMINI_API_KEY.strip()),
        "ready": False,
        "requested_by": current_user.id,
        "message": "Gemini CV parsing and grading will be added in a later phase.",
    }
