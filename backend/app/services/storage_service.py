"""Private Supabase Storage service (backend-only, privileged key).

All CV/document operations go through FastAPI so:
- The Supabase secret / service_role key is never exposed to browsers.
- Firebase ID tokens and user roles are verified before upload, signing, or deletion.
- Every object path is strictly scoped to `users/{uid}/documents/...`.
- Files are validated by extension, MIME type, magic bytes, and size.
"""

import logging
import re
import uuid
from typing import Dict, Optional, Tuple
from urllib.parse import quote

import httpx
from fastapi import status

from app.core.config import settings
from app.core.errors import AppError
from app.db.supabase import build_supabase_headers

logger = logging.getLogger(__name__)

# Extension -> (canonical MIME type, valid magic-byte prefixes)
ALLOWED_CV_SPECS: Dict[str, Tuple[str, Tuple[bytes, ...]]] = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".doc": ("application/msword", (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        (b"PK\x03\x04",),
    ),
}

_SAFE_NAME_RE = re.compile(r"[^a-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    base = (filename or "document").replace("\\", "/").split("/")[-1].strip().lower()
    cleaned = _SAFE_NAME_RE.sub("-", base).strip("-.")
    cleaned = re.sub(r"-+", "-", cleaned)
    return cleaned[:100] or "document"


def extract_extension(filename: str) -> str:
    sanitized = sanitize_filename(filename)
    if "." not in sanitized:
        return ""
    return f".{sanitized.rsplit('.', 1)[1].lower()}"


def validate_cv_file(
    *, filename: str, content_type: Optional[str], data: bytes
) -> Tuple[str, str]:
    """Validate extension, MIME type, magic bytes, and file size.

    Returns (sanitized_filename, canonical_content_type).
    """
    ext = extract_extension(filename)
    spec = ALLOWED_CV_SPECS.get(ext)
    if not spec:
        raise AppError(
            message="Only PDF, DOC, and DOCX files are allowed.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_FILE_TYPE",
        )

    canonical_mime, signatures = spec
    incoming_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if incoming_mime and incoming_mime not in (canonical_mime, "application/octet-stream"):
        raise AppError(
            message=f"File content type '{incoming_mime}' does not match '{ext}'.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_MIME_TYPE",
        )

    if not data:
        raise AppError(
            message="The uploaded file is empty.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="EMPTY_FILE",
        )

    if len(data) > settings.MAX_CV_SIZE_BYTES:
        max_mb = settings.MAX_CV_SIZE_BYTES // (1024 * 1024)
        raise AppError(
            message=f"File exceeds the maximum allowed size of {max_mb} MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            code="FILE_TOO_LARGE",
        )

    if not any(data.startswith(sig) for sig in signatures):
        raise AppError(
            message="File content does not match the declared document format.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_FILE_SIGNATURE",
        )

    return sanitize_filename(filename), canonical_mime


def build_user_cv_path(owner_uid: str, sanitized_filename: str) -> str:
    if not owner_uid or "/" in owner_uid or ".." in owner_uid:
        raise AppError(
            message="Invalid user identifier for storage path.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_OWNER_UID",
        )
    return f"users/{owner_uid}/documents/{uuid.uuid4()}-{sanitized_filename}"


def assert_owner_path(storage_path: str, owner_uid: str) -> None:
    """Prevent path traversal and cross-user document access."""
    expected_prefix = f"users/{owner_uid}/documents/"
    if (
        not storage_path
        or ".." in storage_path
        or "\\" in storage_path
        or not storage_path.startswith(expected_prefix)
    ):
        raise AppError(
            message="Access denied: document path does not belong to the authenticated user.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="STORAGE_ACCESS_DENIED",
        )


def _encode_object_path(storage_path: str) -> str:
    return "/".join(quote(segment, safe="") for segment in storage_path.split("/"))


class SupabaseStorageService:
    """Async REST client for private Supabase Storage bucket operations."""

    def __init__(self, url: str, privileged_key: str, bucket: str) -> None:
        self._project_url = url.rstrip("/")
        self._storage_url = f"{self._project_url}/storage/v1"
        self._bucket = bucket
        self._auth_headers = build_supabase_headers(privileged_key)

    @property
    def bucket(self) -> str:
        return self._bucket

    async def check_bucket_accessible(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{self._storage_url}/bucket/{quote(self._bucket, safe='')}",
                    headers=self._auth_headers,
                )
            return response.status_code == 200
        except Exception:
            return False

    async def upload_object(
        self, storage_path: str, data: bytes, content_type: str
    ) -> str:
        encoded = _encode_object_path(storage_path)
        headers = {
            **self._auth_headers,
            "Content-Type": content_type,
            "x-upsert": "false",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self._storage_url}/object/{quote(self._bucket, safe='')}/{encoded}",
                headers=headers,
                content=data,
            )

        if response.status_code >= 400:
            logger.error(
                "Supabase Storage upload failed (%s) bucket=%s path=%s: %s",
                response.status_code,
                self._bucket,
                storage_path,
                response.text[:400],
            )
            raise AppError(
                message="Failed to upload document to private storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="STORAGE_UPLOAD_FAILED",
            )
        return storage_path

    async def create_signed_url(
        self, storage_path: str, expires_in: Optional[int] = None
    ) -> Tuple[str, int]:
        ttl = int(expires_in or settings.CV_SIGNED_URL_EXPIRES_SECONDS)
        encoded = _encode_object_path(storage_path)
        headers = {**self._auth_headers, "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{self._storage_url}/object/sign/{quote(self._bucket, safe='')}/{encoded}",
                headers=headers,
                json={"expiresIn": ttl},
            )

        if response.status_code >= 400:
            logger.error(
                "Supabase Storage sign failed (%s) bucket=%s path=%s: %s",
                response.status_code,
                self._bucket,
                storage_path,
                response.text[:400],
            )
            raise AppError(
                message="Could not generate a signed download URL for this document.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="STORAGE_SIGN_FAILED",
            )

        payload = response.json()
        signed_rel = payload.get("signedURL") or payload.get("signedUrl") or ""
        if not signed_rel:
            raise AppError(
                message="Storage returned an empty signed URL response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="STORAGE_SIGN_INVALID",
            )

        if signed_rel.startswith("http"):
            return signed_rel, ttl
        if signed_rel.startswith("/storage/v1"):
            return f"{self._project_url}{signed_rel}", ttl
        return f"{self._storage_url}{signed_rel}", ttl

    async def download_object(self, storage_path: str) -> bytes:
        """Download private object bytes strictly on the backend (never public)."""
        encoded = _encode_object_path(storage_path)
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{self._storage_url}/object/{quote(self._bucket, safe='')}/{encoded}",
                headers=self._auth_headers,
            )

        if response.status_code == 404:
            raise AppError(
                message="CV file could not be found in private storage.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="CV_FILE_NOT_FOUND",
            )
        if response.status_code >= 400:
            logger.error(
                "Supabase Storage download failed (%s) bucket=%s path=%s: %s",
                response.status_code,
                self._bucket,
                storage_path,
                response.text[:400],
            )
            raise AppError(
                message="Failed to retrieve document from private storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="STORAGE_DOWNLOAD_FAILED",
            )
        return response.content

    async def delete_object(self, storage_path: str) -> None:
        encoded = _encode_object_path(storage_path)
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.delete(
                f"{self._storage_url}/object/{quote(self._bucket, safe='')}/{encoded}",
                headers=self._auth_headers,
            )

        # Treat 404 as already deleted during cleanup
        if response.status_code >= 400 and response.status_code != 404:
            logger.error(
                "Supabase Storage delete failed (%s) bucket=%s path=%s: %s",
                response.status_code,
                self._bucket,
                storage_path,
                response.text[:400],
            )
            raise AppError(
                message="Failed to delete document from storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="STORAGE_DELETE_FAILED",
            )


_storage_service: Optional[SupabaseStorageService] = None


def get_storage_service() -> SupabaseStorageService:
    """Return configured private Supabase Storage service or raise 503."""
    global _storage_service

    if not settings.is_supabase_configured:
        raise AppError(
            message=(
                "Supabase Storage is not configured on the backend. "
                "Set SUPABASE_URL and SUPABASE_SECRET_KEY (or legacy "
                "SUPABASE_SERVICE_ROLE_KEY) in backend/.env."
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="SUPABASE_NOT_CONFIGURED",
        )

    if _storage_service is None:
        _storage_service = SupabaseStorageService(
            url=settings.SUPABASE_URL,
            privileged_key=settings.supabase_privileged_key,
            bucket=settings.SUPABASE_STORAGE_BUCKET,
        )
    return _storage_service
