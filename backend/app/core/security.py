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


_REQUIRED_CREDENTIAL_FIELDS = ("type", "project_id", "private_key", "client_email")


def _validate_service_account_dict(cred_dict: Any, source_name: str) -> Optional[str]:
    """Validate minimal service-account structure without exposing secret values."""
    if not isinstance(cred_dict, dict):
        return f"{source_name} must be a JSON object."
    if cred_dict.get("type") != "service_account":
        return f"{source_name} must have type='service_account'."
    missing = [f for f in _REQUIRED_CREDENTIAL_FIELDS if not cred_dict.get(f)]
    if missing:
        return f"{source_name} is missing required field(s): {', '.join(missing)}."
    return None


def _init_from_dict(
    cred_dict: Dict[str, Any], options: Optional[Dict[str, str]], source_name: str
) -> Optional[firebase_admin.App]:
    global _firebase_app, _firebase_init_error, _firebase_initialized_with_creds
    validation_error = _validate_service_account_dict(cred_dict, source_name)
    if validation_error:
        _firebase_init_error = validation_error
        logger.warning(validation_error)
        return None
    cred = credentials.Certificate(cred_dict)
    _firebase_app = firebase_admin.initialize_app(cred, options)
    _firebase_initialized_with_creds = True
    _firebase_init_error = None
    logger.info("Firebase Admin initialized from %s.", source_name)
    return _firebase_app


def init_firebase_admin() -> Optional[firebase_admin.App]:
    """Initialize Firebase Admin SDK safely once using env vars (never hardcoded).

    Resolution order:
    1. FIREBASE_CREDENTIALS_PATH (preferred for local development when configured
       and pointing to an existing service-account JSON file).
    2. FIREBASE_CREDENTIALS_JSON (used by Render / cloud deployments).
    Never logs raw JSON, private keys, or credential contents.
    """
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

        # 1. Prefer local service account JSON file when configured
        cred_path = settings.resolve_firebase_credentials_path()
        if cred_path is not None:
            if not cred_path.exists():
                _firebase_init_error = (
                    f"FIREBASE_CREDENTIALS_PATH does not exist: {cred_path}. "
                    "Place your service account JSON there or leave it empty to use "
                    "FIREBASE_CREDENTIALS_JSON."
                )
                logger.warning(_firebase_init_error)
            else:
                try:
                    raw_text = cred_path.read_text(encoding="utf-8")
                    cred_dict = json.loads(raw_text)
                    app = _init_from_dict(
                        cred_dict, options, "FIREBASE_CREDENTIALS_PATH"
                    )
                    if app is not None:
                        return app
                except json.JSONDecodeError:
                    _firebase_init_error = (
                        f"FIREBASE_CREDENTIALS_PATH is not valid JSON: {cred_path}"
                    )
                    logger.warning(_firebase_init_error)
                except PermissionError:
                    _firebase_init_error = (
                        f"Permission denied reading FIREBASE_CREDENTIALS_PATH: {cred_path}"
                    )
                    logger.warning(_firebase_init_error)
                except Exception as exc:
                    _firebase_init_error = (
                        f"Failed to initialize Firebase Admin from file ({type(exc).__name__})."
                    )
                    logger.warning(_firebase_init_error)

                # If a local file path was explicitly configured and failed, do not
                # silently mask it unless FIREBASE_CREDENTIALS_JSON is also valid.
                if not settings.FIREBASE_CREDENTIALS_JSON.strip():
                    return None

        # 2. Fallback / cloud deployment: single-line FIREBASE_CREDENTIALS_JSON
        raw_json = settings.FIREBASE_CREDENTIALS_JSON.strip()
        if raw_json:
            try:
                cred_dict = json.loads(raw_json)
                return _init_from_dict(cred_dict, options, "FIREBASE_CREDENTIALS_JSON")
            except json.JSONDecodeError:
                _firebase_init_error = (
                    "FIREBASE_CREDENTIALS_JSON is not valid single-line JSON. "
                    "For local development, remove/blank FIREBASE_CREDENTIALS_JSON in "
                    "backend/.env and use FIREBASE_CREDENTIALS_PATH instead."
                )
                logger.warning(_firebase_init_error)
                return None
            except Exception as exc:
                _firebase_init_error = (
                    "Failed to initialize Firebase Admin from FIREBASE_CREDENTIALS_JSON "
                    f"({type(exc).__name__})."
                )
                logger.warning(_firebase_init_error)
                return None

        if not _firebase_init_error:
            _firebase_init_error = (
                "Firebase Admin service account credentials are not configured. "
                "Set FIREBASE_CREDENTIALS_PATH (local) or FIREBASE_CREDENTIALS_JSON "
                "(Render/cloud) in backend/.env."
            )
            logger.warning(_firebase_init_error)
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
