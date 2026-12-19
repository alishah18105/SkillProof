"""Lightweight, dependency-clean Supabase PostgREST client (backend only).

Supports both:
- Modern Supabase Secret Keys (`sb_secret_...`) sent ONLY in the `apikey` header.
- Legacy JWT `service_role` keys sent in both `apikey` and `Authorization: Bearer`.

Never expose privileged Supabase keys to the frontend.
"""

import logging
import re
from typing import Any, Dict, List, Optional

import httpx
from fastapi import status

from app.core.config import settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_RPC_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,64}$")


def extract_rpc_error_code(response: httpx.Response) -> Optional[str]:
    """Safely extract an uppercase domain error token raised by a Postgres RPC."""
    try:
        payload = response.json()
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    msg = str(payload.get("message") or "").strip()
    if _RPC_CODE_RE.match(msg):
        return msg
    return None


def build_supabase_headers(privileged_key: str) -> Dict[str, str]:
    """Build safe Supabase gateway headers for secret or legacy service_role keys."""
    headers: Dict[str, str] = {"apikey": privileged_key}
    # Modern sb_secret_ keys are NOT JWTs and must NOT be sent as Bearer tokens.
    if not privileged_key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {privileged_key}"
    return headers


class SupabaseClient:
    """Async REST client wrapping Supabase PostgREST for server-side access."""

    def __init__(self, url: str, privileged_key: str) -> None:
        self._url = url.rstrip("/")
        self._base_url = f"{self._url}/rest/v1"
        self._headers = {
            **build_supabase_headers(privileged_key),
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    async def _request(
        self,
        method: str,
        table: str,
        *,
        params: Optional[Dict[str, str]] = None,
        json_body: Optional[Any] = None,
        prefer: Optional[str] = None,
    ) -> Any:
        headers = dict(self._headers)
        if prefer:
            headers["Prefer"] = prefer

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.request(
                method=method,
                url=f"{self._base_url}/{table}",
                headers=headers,
                params=params,
                json=json_body,
            )

        if response.status_code >= 400:
            rpc_code = extract_rpc_error_code(response)
            logger.error(
                "Supabase %s %s failed (%s, rpc_code=%s): %s",
                method,
                table,
                response.status_code,
                rpc_code,
                response.text[:500],
            )
            details = (
                {"status": response.status_code, "detail": response.text[:300]}
                if settings.DEBUG
                else {}
            )
            raise AppError(
                message="Database operation failed.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="DATABASE_ERROR",
                details=details,
                rpc_code=rpc_code,
            )

        if not response.text:
            return None
        return response.json()

    async def select_one(
        self, table: str, filters: Dict[str, str], columns: str = "*"
    ) -> Optional[Dict[str, Any]]:
        params = {"select": columns, **filters, "limit": "1"}
        rows: List[Dict[str, Any]] = await self._request("GET", table, params=params)
        return rows[0] if rows else None

    async def select_many(
        self,
        table: str,
        filters: Optional[Dict[str, str]] = None,
        columns: str = "*",
        order: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, str] = {"select": columns}
        if filters:
            params.update(filters)
        if order:
            params["order"] = order
        return await self._request("GET", table, params=params) or []

    async def insert_one(self, table: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        rows: List[Dict[str, Any]] = await self._request(
            "POST", table, json_body=payload
        )
        return rows[0] if rows else payload

    async def update(
        self, table: str, filters: Dict[str, str], payload: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        return (
            await self._request("PATCH", table, params=filters, json_body=payload) or []
        )

    async def upsert_one(
        self, table: str, payload: Dict[str, Any], on_conflict: str
    ) -> Dict[str, Any]:
        rows: List[Dict[str, Any]] = await self._request(
            "POST",
            table,
            params={"on_conflict": on_conflict},
            json_body=payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0] if rows else payload

    async def delete(
        self, table: str, filters: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        return await self._request("DELETE", table, params=filters) or []

    async def rpc(self, fn_name: str, params: Dict[str, Any]) -> Any:
        """Invoke a PostgreSQL RPC function via PostgREST."""
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{self._base_url}/rpc/{fn_name}",
                headers=self._headers,
                json=params,
            )

        if response.status_code >= 400:
            rpc_code = extract_rpc_error_code(response)
            logger.error(
                "Supabase RPC %s failed (%s, rpc_code=%s): %s",
                fn_name,
                response.status_code,
                rpc_code,
                response.text[:500],
            )
            raise AppError(
                message="Database operation failed.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="DATABASE_RPC_ERROR",
                details=(
                    {"status": response.status_code, "detail": response.text[:300]}
                    if settings.DEBUG
                    else {}
                ),
                rpc_code=rpc_code,
            )

        if not response.text:
            return None
        return response.json()

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{self._base_url}/users",
                    headers=build_supabase_headers(self._headers["apikey"]),
                    params={"select": "id", "limit": "1"},
                )
            if response.status_code >= 400:
                logger.warning(
                    "Supabase DB health check failed (%s): %s",
                    response.status_code,
                    response.text[:300],
                )
                return False
            return True
        except Exception as exc:
            logger.warning("Supabase DB health check error: %s", type(exc).__name__)
            return False


_supabase_client: Optional[SupabaseClient] = None


def get_supabase_client() -> SupabaseClient:
    """Return configured Supabase client or raise 503 if env vars are missing."""
    global _supabase_client

    if not settings.is_supabase_configured:
        raise AppError(
            message=(
                "Supabase PostgreSQL is not configured on the backend. "
                "Set SUPABASE_URL and SUPABASE_SECRET_KEY (or legacy "
                "SUPABASE_SERVICE_ROLE_KEY) in backend/.env."
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="SUPABASE_NOT_CONFIGURED",
        )

    if _supabase_client is None:
        _supabase_client = SupabaseClient(
            url=settings.SUPABASE_URL,
            privileged_key=settings.supabase_privileged_key,
        )
    return _supabase_client
