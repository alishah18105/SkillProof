"""Authentication and role-based authorization dependencies for FastAPI routes."""

import asyncio
from typing import Any, Dict, Optional

from fastapi import Depends, Header, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import verify_app_check_token, verify_firebase_id_token
from app.db.supabase import SupabaseClient, get_supabase_client
from app.schemas.auth import UserProfile
from app.services.auth_service import get_user_by_uid

bearer_scheme = HTTPBearer(auto_error=False)


async def verify_app_check_if_enforced(
    x_firebase_appcheck: Optional[str] = Header(default=None, alias="X-Firebase-AppCheck"),
) -> None:
    """Enforce Firebase App Check on FastAPI endpoints when APP_CHECK_ENFORCED=true."""
    if not settings.APP_CHECK_ENFORCED:
        return
    if not x_firebase_appcheck:
        raise AppError(
            message="Missing X-Firebase-AppCheck header.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="MISSING_APP_CHECK_TOKEN",
        )
    await asyncio.to_thread(verify_app_check_token, x_firebase_appcheck)


async def get_firebase_claims(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    _: None = Depends(verify_app_check_if_enforced),
) -> Dict[str, Any]:
    """Verify the Bearer Firebase ID token attached to the incoming request."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise AppError(
            message="Missing or invalid Authorization header. Expected Bearer <token>.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="MISSING_TOKEN",
        )
    return await asyncio.to_thread(verify_firebase_id_token, credentials.credentials)


async def get_current_user(
    claims: Dict[str, Any] = Depends(get_firebase_claims),
    db: SupabaseClient = Depends(get_supabase_client),
) -> UserProfile:
    """Resolve the canonical user profile & server-assigned role from Supabase."""
    uid = claims.get("uid")
    if not uid:
        raise AppError(
            message="Invalid authentication claims: missing uid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_TOKEN_CLAIMS",
        )

    user = await get_user_by_uid(db, uid)
    if not user:
        raise AppError(
            message="Account is authenticated with Firebase but not registered in SkillProof.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="PROFILE_NOT_FOUND",
        )

    if not user.is_active:
        raise AppError(
            message="This account has been deactivated.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="ACCOUNT_DISABLED",
        )
    return user


async def require_student(
    current_user: UserProfile = Depends(get_current_user),
) -> UserProfile:
    """Enforce that the authenticated user has the server-verified `student` role."""
    if current_user.role != "student":
        raise AppError(
            message="Student role is required to access this resource.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="STUDENT_ROLE_REQUIRED",
        )
    return current_user


async def require_hr(
    current_user: UserProfile = Depends(get_current_user),
) -> UserProfile:
    """Enforce that the authenticated user has the server-verified `hr` role."""
    if current_user.role != "hr":
        raise AppError(
            message="HR role is required to access this resource.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="HR_ROLE_REQUIRED",
        )
    return current_user
