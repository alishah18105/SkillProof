from typing import Any, Dict

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_user, get_firebase_claims
from app.db.supabase import SupabaseClient, get_supabase_client
from app.schemas.auth import (
    AuthResponse,
    HRRegisterRequest,
    StudentRegisterRequest,
    UpdateProfileRequest,
    UserProfile,
)
from app.services.auth_service import register_hr, register_student, update_user_profile

router = APIRouter(prefix="/auth", tags=["Authentication & Profiles"])


@router.get("/me", response_model=UserProfile)
async def get_me(current_user: UserProfile = Depends(get_current_user)) -> UserProfile:
    """Return the authenticated user's canonical server-verified profile and role."""
    return current_user


@router.patch("/me", response_model=UserProfile)
async def update_me(
    payload: UpdateProfileRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: SupabaseClient = Depends(get_supabase_client),
) -> UserProfile:
    """Update allowed profile fields (never permits changing `role`)."""
    return await update_user_profile(
        db,
        current_user.id,
        full_name=payload.full_name,
        avatar_url=payload.avatar_url,
    )


@router.post(
    "/register/student",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_student_endpoint(
    payload: StudentRegisterRequest,
    claims: Dict[str, Any] = Depends(get_firebase_claims),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AuthResponse:
    """Register or reconcile a Firebase-authenticated user as a Student."""
    user = await register_student(db, claims, full_name=payload.full_name)
    return AuthResponse(user=user, message="Student account verified and ready.")


@router.post(
    "/register/hr",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_hr_endpoint(
    payload: HRRegisterRequest,
    claims: Dict[str, Any] = Depends(get_firebase_claims),
    db: SupabaseClient = Depends(get_supabase_client),
) -> AuthResponse:
    """Register a Firebase-authenticated user as HR using trusted authorization."""
    user = await register_hr(
        db,
        claims,
        full_name=payload.full_name,
        company_name=payload.company_name,
        job_title=payload.job_title,
        invite_code=payload.invite_code,
    )
    return AuthResponse(user=user, message="HR account verified and ready.")
