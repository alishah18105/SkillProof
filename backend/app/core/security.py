"""Firebase Admin SDK initialization and ID token verification."""

import json
import logging
import threading
from typing import Any, Dict, Optional

import firebase_admin
from fastapi import status
from firebase_admin import app_check as firebase_app_check
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials

from app.core.config import settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_init_lock = threading.Lock()
_firebase_app: Optional[firebase_admin.App] = None
_firebase_init_error: Optional[str] = None
_firebase_initialized_with_creds: bool = False


def init_firebase_admin() -> Optional[firebase_admin.App]:
    """Initialize Firebase Admin SDK safely once using env vars (never hardcoded)."""
    global _firebase_app, _firebase_init_error, _firebase_initialized_with_creds

    if _firebase_app is not None:
        return _firebase_app

    with _init_lock:
        if _firebase_app is not None:
            return _firebase_app

        if firebase_admin._apps:
            _firebase_app = firebase_admin.get_app()
            _firebase_initialized_with_creds = True
            return _firebase_app

        options = (
            {"projectId": settings.FIREBASE_PROJECT_ID.strip()}
            if settings.FIREBASE_PROJECT_ID.strip()
            else None
        )

        try:
            if settings.FIREBASE_CREDENTIALS_JSON.strip():
                cred_dict = json.loads(settings.FIREBASE_CREDENTIALS_JSON)
                cred = credentials.Certificate(cred_dict)
                _firebase_app = firebase_admin.initialize_app(cred, options)
                _firebase_initialized_with_creds = True
                _firebase_init_error = None
                logger.info("Firebase Admin initialized from FIREBASE_CREDENTIALS_JSON.")
                return _firebase_app

            cred_path = settings.resolve_firebase_credentials_path()
            if cred_path is not None:
                if not cred_path.exists():
                    _firebase_init_error = (
                        f"FIREBASE_CREDENTIALS_PATH does not exist: {cred_path}"
                    )
                    logger.warning(_firebase_init_error)
                    return None
                cred = credentials.Certificate(str(cred_path))
                _firebase_app = firebase_admin.initialize_app(cred, options)
                _firebase_initialized_with_creds = True
                _firebase_init_error = None
                logger.info("Firebase Admin initialized from FIREBASE_CREDENTIALS_PATH.")
                return _firebase_app

            _firebase_init_error = (
                "Firebase Admin service account credentials are not configured. "
                "Set FIREBASE_CREDENTIALS_PATH or FIREBASE_CREDENTIALS_JSON in backend/.env."
            )
            logger.warning(_firebase_init_error)
            return None
        except Exception as exc:
            _firebase_init_error = f"Failed to initialize Firebase Admin SDK: {exc}"
            logger.exception(_firebase_init_error)
            return None


def is_firebase_admin_ready() -> bool:
    if _firebase_app is None:
        init_firebase_admin()
    return _firebase_app is not None and _firebase_initialized_with_creds


def get_firebase_init_error() -> Optional[str]:
    return _firebase_init_error


def verify_firebase_id_token(id_token: str) -> Dict[str, Any]:
    """Verify a Firebase ID token and return its decoded claims.

    Raises AppError(503) if Firebase Admin SDK is not yet configured,
    or AppError(401) if the token is invalid, expired, or revoked.
    """
    if not is_firebase_admin_ready():
        raise AppError(
            message=_firebase_init_error
            or "Firebase Admin SDK is not configured on the backend.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FIREBASE_ADMIN_NOT_CONFIGURED",
        )

    try:
        decoded = firebase_auth.verify_id_token(
            id_token, app=_firebase_app, check_revoked=True
        )
        return decoded
    except firebase_auth.RevokedIdTokenError as exc:
        raise AppError(
            message="Authentication token has been revoked. Please sign in again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="TOKEN_REVOKED",
        ) from exc
    except firebase_auth.ExpiredIdTokenError as exc:
        raise AppError(
            message="Authentication token has expired. Please refresh your session.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="TOKEN_EXPIRED",
        ) from exc
    except firebase_auth.InvalidIdTokenError as exc:
        raise AppError(
            message="Invalid Firebase authentication token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_TOKEN",
        ) from exc
    except Exception as exc:
        raise AppError(
            message="Could not verify authentication token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="TOKEN_VERIFICATION_FAILED",
        ) from exc


def verify_app_check_token(app_check_token: str) -> Dict[str, Any]:
    """Verify a Firebase App Check token using Firebase Admin SDK.

    Must be used by FastAPI endpoints when APP_CHECK_ENFORCED=true;
    frontend App Check initialization alone does not protect custom backends.
    """
    if not is_firebase_admin_ready():
        raise AppError(
            message=_firebase_init_error
            or "Firebase Admin SDK is not configured on the backend.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FIREBASE_ADMIN_NOT_CONFIGURED",
        )
    try:
        return firebase_app_check.verify_token(app_check_token, app=_firebase_app)
    except Exception as exc:
        raise AppError(
            message="Invalid or expired Firebase App Check token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_APP_CHECK_TOKEN",
        ) from exc


def set_user_role_claim(uid: str, role: str) -> None:
    """Assign a trusted role custom claim via Firebase Admin SDK."""
    if not is_firebase_admin_ready():
        return
    try:
        user = firebase_auth.get_user(uid, app=_firebase_app)
        claims = dict(user.custom_claims or {})
        claims["role"] = role
        firebase_auth.set_custom_user_claims(uid, claims, app=_firebase_app)
    except Exception as exc:
        logger.warning("Could not set custom claim for uid=%s: %s", uid, exc)
