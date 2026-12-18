from fastapi import APIRouter

from app.core.config import settings
from app.core.security import is_firebase_admin_ready
from app.db.supabase import get_supabase_client
from app.services.storage_service import get_storage_service

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("")
async def health_check() -> dict:
    """Report API health and integration readiness (never leaks secrets)."""
    supabase_ready = False
    storage_ready = False
    if settings.is_supabase_configured:
        supabase_ready = await get_supabase_client().health_check()
        storage_ready = await get_storage_service().check_bucket_accessible()

    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "integrations": {
            "firebase_admin_ready": is_firebase_admin_ready(),
            "app_check_enforced": settings.APP_CHECK_ENFORCED,
            "supabase_configured": settings.is_supabase_configured,
            "supabase_key_type": settings.supabase_key_type,
            "supabase_reachable": supabase_ready,
            "supabase_storage_bucket": settings.SUPABASE_STORAGE_BUCKET,
            "supabase_storage_reachable": storage_ready,
            "hr_invite_code_configured": bool(settings.HR_INVITE_CODE.strip()),
            "hr_allowed_domains_configured": bool(settings.hr_allowed_domains_list),
            "gemini_configured": bool(settings.GEMINI_API_KEY.strip()),
        },
    }
