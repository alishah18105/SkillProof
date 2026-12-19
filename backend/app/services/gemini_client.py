"""Shared, reliability-hardened Gemini API client helper (backend-only).

Centralizes timeout configuration, retry/backoff policy for transient errors
(429/503/504/timeouts), fail-fast handling for permanent errors (400/401/403/404),
configured fallback model chains, strict JSON/Pydantic validation, and
privacy-safe metadata logging.
"""

import json
import logging
import random
import time
from typing import Optional, Tuple, Type, TypeVar

from fastapi import status
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

TRANSIENT_HTTP_CODES = frozenset({429, 503, 504})
PERMANENT_HTTP_CODES = frozenset({400, 401, 403, 404})


def redact_secret(text: str, secret: str) -> str:
    if secret and len(secret) >= 6:
        return text.replace(secret, "[REDACTED]")
    return text


def extract_error_code(exc: Exception) -> Optional[int]:
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    return None


def is_timeout_error(exc: Exception) -> bool:
    code = extract_error_code(exc)
    if code == 504 or isinstance(exc, TimeoutError):
        return True
    if "timeout" in type(exc).__name__.lower():
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("deadline_exceeded", "timed out", "timeout", "deadline expired")
    )


def is_transient_error(exc: Exception) -> bool:
    code = extract_error_code(exc)
    if code in PERMANENT_HTTP_CODES:
        return False
    if code in TRANSIENT_HTTP_CODES:
        return True
    if is_timeout_error(exc):
        return True
    msg = f"{getattr(exc, 'status', '')} {exc}".upper()
    if any(
        token in msg
        for token in (
            "INVALID_ARGUMENT",
            "UNAUTHENTICATED",
            "PERMISSION_DENIED",
            "API_KEY_INVALID",
        )
    ):
        return False
    return any(
        token in msg
        for token in (
            "RESOURCE_EXHAUSTED",
            "UNAVAILABLE",
            "DEADLINE_EXCEEDED",
            "OVERLOADED",
            "CONNECTION RESET",
            "CONNECTERROR",
            "READERROR",
            "GETADDRINFO",
            "NAME RESOLUTION",
        )
    )


def compute_backoff_delay(
    attempt_index: int,
    base_seconds: float,
    max_seconds: float,
) -> float:
    base = max(0.1, base_seconds)
    cap = max(base, max_seconds)
    exp_delay = min(cap, base * (2 ** attempt_index))
    jitter = random.uniform(0.0, min(0.5, 0.25 * base))
    return round(min(cap + jitter, exp_delay + jitter), 2)


def map_gemini_exception(exc: Exception, operation_label: str = "AI request") -> AppError:
    code = extract_error_code(exc)
    if code in (401, 403):
        return AppError(
            message="AI service authentication failed. Please try again later.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_AUTH_ERROR",
        )
    if code == 400:
        return AppError(
            message=f"{operation_label} could not be processed. Please try again later.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_INVALID_REQUEST",
        )
    if code == 404:
        return AppError(
            message="Configured AI model is currently unavailable. Please contact support.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_MODEL_NOT_FOUND",
        )
    if code == 429 or "RESOURCE_EXHAUSTED" in str(exc).upper():
        return AppError(
            message="AI service rate limit reached. Please wait a moment and try again.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="GEMINI_RATE_LIMITED",
        )
    if code == 503 or "UNAVAILABLE" in str(exc).upper():
        return AppError(
            message="The AI service is temporarily busy. Please try again shortly.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GEMINI_UNAVAILABLE",
        )
    if is_timeout_error(exc):
        return AppError(
            message=f"{operation_label} timed out after multiple attempts. Please try again in a moment.",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code="GEMINI_TIMEOUT",
        )
    return AppError(
        message=f"{operation_label} could not be completed. Please try again.",
        status_code=status.HTTP_502_BAD_GATEWAY,
        code="GEMINI_API_ERROR" if code is not None else "GEMINI_ERROR",
    )


def generate_structured_with_gemini(
    *,
    prompt: str,
    system_instruction: str,
    response_schema: Type[T],
    operation_label: str = "AI analysis",
    temperature: float = 0.1,
    timeout_seconds: Optional[float] = None,
    max_output_tokens: Optional[int] = None,
) -> Tuple[T, str]:
    """Execute a structured-JSON Gemini request with bounded retries and fallback.

    Returns (validated_pydantic_model, model_name_used).
    Logs only safe metadata (never prompts, CV text, answer keys, or API keys).
    """
    api_key = settings.GEMINI_API_KEY.strip()
    models_chain = settings.gemini_models_chain
    if not api_key:
        raise AppError(
            message="AI service is not configured on the server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GEMINI_NOT_CONFIGURED",
        )

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise AppError(
            message="Gemini SDK (google-genai) is not installed on the server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GEMINI_SDK_MISSING",
        ) from exc

    effective_timeout = (
        float(timeout_seconds)
        if timeout_seconds is not None
        else float(settings.GEMINI_TIMEOUT_SECONDS)
    )
    timeout_ms = max(1000, int(effective_timeout * 1000))
    max_retries = max(0, int(settings.GEMINI_MAX_RETRIES))
    max_attempts = 1 + max_retries
    backoff_base = float(settings.GEMINI_RETRY_BACKOFF_SECONDS)
    backoff_max = float(settings.GEMINI_RETRY_MAX_DELAY_SECONDS)

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )

    gen_config_kwargs = {
        "system_instruction": system_instruction,
        "response_mime_type": "application/json",
        "response_schema": response_schema,
        "temperature": temperature,
        "thinking_config": types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.MINIMAL
        ),
    }
    if max_output_tokens is not None:
        gen_config_kwargs["max_output_tokens"] = max_output_tokens
    gen_config = types.GenerateContentConfig(**gen_config_kwargs)

    last_exc: Optional[Exception] = None
    response = None
    chosen_model = models_chain[0]

    for model_idx, model_name in enumerate(models_chain):
        chosen_model = model_name
        for attempt in range(max_attempts):
            started = time.perf_counter()
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=gen_config,
                )
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                logger.info(
                    "Gemini %s succeeded (model=%s, attempt=%d/%d, elapsed_ms=%d)",
                    operation_label,
                    model_name,
                    attempt + 1,
                    max_attempts,
                    elapsed_ms,
                )
                break
            except Exception as exc:
                last_exc = exc
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                err_code = extract_error_code(exc)
                transient = is_transient_error(exc)
                logger.warning(
                    "Gemini %s failed (model=%s, attempt=%d/%d, code=%s, "
                    "transient=%s, type=%s, elapsed_ms=%d)",
                    operation_label,
                    model_name,
                    attempt + 1,
                    max_attempts,
                    err_code,
                    transient,
                    type(exc).__name__,
                    elapsed_ms,
                )
                if not transient:
                    raise map_gemini_exception(exc, operation_label) from exc
                if attempt < max_retries:
                    delay = compute_backoff_delay(attempt, backoff_base, backoff_max)
                    logger.info(
                        "Retrying Gemini %s (model=%s, next_attempt=%d/%d, delay_s=%.2f)",
                        operation_label,
                        model_name,
                        attempt + 2,
                        max_attempts,
                        delay,
                    )
                    time.sleep(delay)

        if response is not None:
            break

        if model_idx + 1 < len(models_chain):
            logger.warning(
                "Gemini model %s exhausted retries for %s; trying fallback model %s",
                model_name,
                operation_label,
                models_chain[model_idx + 1],
            )

    if response is None:
        if last_exc is not None:
            raise map_gemini_exception(last_exc, operation_label) from last_exc
        raise AppError(
            message=f"{operation_label} could not be completed. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_ERROR",
        )

    raw_output = (getattr(response, "text", None) or "").strip()
    if not raw_output:
        raise AppError(
            message=f"{operation_label} returned an empty response. No data was saved.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_EMPTY_RESPONSE",
        )

    try:
        parsed_json = json.loads(raw_output)
        validated = response_schema.model_validate(parsed_json)
    except (json.JSONDecodeError, ValidationError) as exc:
        logger.warning(
            "Invalid structured output from Gemini for %s (model=%s, type=%s)",
            operation_label,
            chosen_model,
            type(exc).__name__,
        )
        raise AppError(
            message=f"{operation_label} returned an invalid response format. Nothing was saved.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_INVALID_OUTPUT",
        ) from exc

    model_used = getattr(response, "model_version", None) or chosen_model
    return validated, str(model_used)
