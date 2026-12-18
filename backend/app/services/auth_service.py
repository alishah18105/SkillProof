"""Trusted identity synchronization and role assignment service."""

import asyncio
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import status

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import set_user_role_claim
from app.db.supabase import SupabaseClient
from app.schemas.auth import UserProfile


def _extract_provider(claims: Dict[str, Any]) -> str:
    firebase_info = claims.get("firebase") or {}
    return str(firebase_info.get("sign_in_provider") or "password")


def _hash_invite_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


def _is_domain_allowed(email: str) -> bool:
    allowed = settings.hr_allowed_domains_list
    if not allowed or "@" not in email:
        return False
    domain = email.rsplit("@", 1)[1].lower().strip()
    return domain in allowed


async def _validate_hr_authorization(
    db: SupabaseClient,
    email: str,
    email_verified: bool,
    invite_code: Optional[str],
) -> Optional[str]:
    """Validate that the caller is authorized to receive the `hr` role.

    Checks in order:
    1. Matches backend-configured `HR_INVITE_CODE` (constant-time compare).
    2. Matches an active, unused, SHA-256 hashed invitation in `public.hr_invitations`.
    3. Email is VERIFIED and its domain is listed in `HR_ALLOWED_EMAIL_DOMAINS`.

    Returns the matched `hr_invitations.id` if a DB invite was consumed, else None.
    """
    cleaned_code = (invite_code or "").strip()

    # 1. Environment-configured shared HR invite code
    if cleaned_code and settings.HR_INVITE_CODE.strip():
        if hmac.compare_digest(cleaned_code, settings.HR_INVITE_CODE.strip()):
            return None

    # 2. Database-stored single-use HR invitation
    if cleaned_code:
        code_hash = _hash_invite_code(cleaned_code)
        invite = await db.select_one(
            "hr_invitations",
            filters={
                "invite_code_hash": f"eq.{code_hash}",
                "used_at": "is.null",
            },
        )
        if invite:
            invite_email = (invite.get("email") or "").strip().lower()
            if invite_email and invite_email != email.lower():
                raise AppError(
                    message="This HR invitation code is assigned to a different email address.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="HR_INVITE_EMAIL_MISMATCH",
                )
            expires_at = invite.get("expires_at")
            if expires_at:
                exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if exp_dt < datetime.now(timezone.utc):
                    raise AppError(
                        message="This HR invitation code has expired.",
                        status_code=status.HTTP_403_FORBIDDEN,
                        code="HR_INVITE_EXPIRED",
                    )
            return str(invite["id"])

    # 3. Allow-listed corporate email domain (ONLY when email ownership is verified!)
    if _is_domain_allowed(email):
        if not email_verified:
            raise AppError(
                message=(
                    "Please verify your corporate email address before registering "
                    "as HR without an invite code (or sign in with Google)."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
                code="HR_EMAIL_NOT_VERIFIED",
            )
        return None

    raise AppError(
        message=(
            "HR registration requires a valid organization invite code "
            "or a verified approved corporate email domain."
        ),
        status_code=status.HTTP_403_FORBIDDEN,
        code="HR_AUTHORIZATION_REQUIRED",
    )


async def get_user_by_uid(db: SupabaseClient, uid: str) -> Optional[UserProfile]:
    row = await db.select_one("users", filters={"id": f"eq.{uid}"})
    if not row:
        return None
    return UserProfile(**row)


async def register_student(
    db: SupabaseClient, claims: Dict[str, Any], full_name: str
) -> UserProfile:
    uid = claims["uid"]
    email = (claims.get("email") or "").strip().lower()
    if not email:
        raise AppError(
            message="Authenticated account must have a verified email address.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="EMAIL_REQUIRED",
        )

    existing = await get_user_by_uid(db, uid)
    if existing:
        if existing.role != "student":
            raise AppError(
                message="This account is already registered as an HR user.",
                status_code=status.HTTP_409_CONFLICT,
                code="ROLE_CONFLICT",
            )
        return existing

    provider = _extract_provider(claims)
    created = await db.insert_one(
        "users",
        {
            "id": uid,
            "email": email,
            "role": "student",
            "full_name": full_name.strip() or (claims.get("name") or "").strip(),
            "avatar_url": claims.get("picture"),
            "auth_provider": provider,
        },
    )
    await db.insert_one("student_profiles", {"user_id": uid})
    await asyncio.to_thread(set_user_role_claim, uid, "student")
    return UserProfile(**created)


async def register_hr(
    db: SupabaseClient,
    claims: Dict[str, Any],
    *,
    full_name: str,
    company_name: str,
    job_title: Optional[str],
    invite_code: Optional[str],
) -> UserProfile:
    uid = claims["uid"]
    email = (claims.get("email") or "").strip().lower()
    if not email:
        raise AppError(
            message="Authenticated account must have a verified email address.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="EMAIL_REQUIRED",
        )

    existing = await get_user_by_uid(db, uid)
    if existing:
        if existing.role != "hr":
            raise AppError(
                message=(
                    "This account is registered as a student and cannot be "
                    "self-promoted to HR."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
                code="ROLE_UPGRADE_FORBIDDEN",
            )
        return existing

    email_verified = bool(claims.get("email_verified") is True)
    consumed_invite_id = await _validate_hr_authorization(
        db, email, email_verified, invite_code
    )

    # Atomically claim single-use DB invitation before creating user record
    if consumed_invite_id:
        claimed_rows = await db.update(
            "hr_invitations",
            filters={
                "id": f"eq.{consumed_invite_id}",
                "used_at": "is.null",
            },
            payload={"used_at": datetime.now(timezone.utc).isoformat()},
        )
        if not claimed_rows:
            raise AppError(
                message="This HR invitation code has already been used.",
                status_code=status.HTTP_409_CONFLICT,
                code="HR_INVITE_ALREADY_USED",
            )

    provider = _extract_provider(claims)
    created = await db.insert_one(
        "users",
        {
            "id": uid,
            "email": email,
            "role": "hr",
            "full_name": full_name.strip() or (claims.get("name") or "").strip(),
            "avatar_url": claims.get("picture"),
            "auth_provider": provider,
        },
    )
    await db.insert_one(
        "hr_profiles",
        {
            "user_id": uid,
            "company_name": company_name.strip(),
            "job_title": (job_title or "").strip() or None,
            "verified_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    if consumed_invite_id:
        await db.update(
            "hr_invitations",
            filters={"id": f"eq.{consumed_invite_id}"},
            payload={"used_by": uid},
        )

    await asyncio.to_thread(set_user_role_claim, uid, "hr")
    return UserProfile(**created)


async def update_user_profile(
    db: SupabaseClient,
    uid: str,
    *,
    full_name: Optional[str] = None,
    avatar_url: Optional[str] = None,
) -> UserProfile:
    updates: Dict[str, Any] = {}
    if full_name is not None:
        updates["full_name"] = full_name.strip()
    if avatar_url is not None:
        updates["avatar_url"] = avatar_url.strip() or None

    if not updates:
        existing = await get_user_by_uid(db, uid)
        if not existing:
            raise AppError("User profile not found.", status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND")
        return existing

    rows = await db.update("users", filters={"id": f"eq.{uid}"}, payload=updates)
    if not rows:
        raise AppError("User profile not found.", status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND")
    return UserProfile(**rows[0])
