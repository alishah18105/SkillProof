"""Gemini structured CV analysis service (backend-only).

Uses the existing `google-genai` SDK, `GEMINI_API_KEY`, and `GEMINI_MODEL`.
Includes explicit per-attempt timeouts, bounded exponential backoff retries
for transient errors (429/503/504/timeouts), optional configured fallback
models, strict Pydantic validation, and privacy-safe logging.
"""

import json
import logging
import random
import time
from typing import List, Optional, Tuple

from fastapi import status
from pydantic import ValidationError

from app.core.config import settings
from app.core.errors import AppError
from app.schemas.skills import GeminiCVAnalysis, GeminiExtractedSkill
from app.services.skill_normalizer import (
    CANONICAL_CATEGORIES,
    normalize_category,
    normalize_skill,
)

logger = logging.getLogger(__name__)

TRANSIENT_HTTP_CODES = frozenset({429, 503, 504})
PERMANENT_HTTP_CODES = frozenset({400, 401, 403, 404})

_SYSTEM_INSTRUCTION = (
    "You are a careful technical resume parser for SkillProof. "
    "Extract ONLY skills, education, projects, certifications, and work experience "
    "that are explicitly supported by the provided CV text. "
    "Do NOT invent, infer, or guess skills that are not mentioned. "
    "Do NOT calculate job match scores. "
    "Use ONLY these exact skill categories: "
    + ", ".join(CANONICAL_CATEGORIES)
    + ". "
    "Normalize common aliases (e.g., Postgres -> PostgreSQL, JS -> JavaScript, "
    "Py -> Python, ReactJS -> React). "
    "For each skill, provide brief evidence from the CV explaining where it appeared. "
    "Return valid JSON matching the requested schema."
)


def _redact(text: str, secret: str) -> str:
    if secret and len(secret) >= 6:
        return text.replace(secret, "[REDACTED]")
    return text


def _build_prompt(cv_text: str) -> str:
    return (
        "Analyze the following CV text (personal email/phone redacted) and extract "
        "skills across programming languages, frontend, backend, frameworks/libraries, "
        "databases, development tools, cloud technologies, AI/machine learning, and "
        "soft skills, along with education, projects, certifications, and work experience.\n\n"
        "CV TEXT:\n"
        "---\n"
        f"{cv_text}\n"
        "---"
    )


def _normalize_analysis(analysis: GeminiCVAnalysis) -> GeminiCVAnalysis:
    seen = set()
    clean_skills: List[GeminiExtractedSkill] = []
    for item in analysis.skills:
        key, display_name = normalize_skill(item.name)
        if not key or key in seen:
            continue
        seen.add(key)
        clean_skills.append(
            GeminiExtractedSkill(
                name=display_name[:80],
                category=normalize_category(item.category),
                evidence=(item.evidence or "").strip()[:300],
            )
        )
    return GeminiCVAnalysis(
        skills=clean_skills,
        education=analysis.education,
        projects=analysis.projects,
        certifications=[c.strip() for c in analysis.certifications if c and c.strip()],
        experience=analysis.experience,
    )


def _extract_error_code(exc: Exception) -> Optional[int]:
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    return None


def _is_timeout_error(exc: Exception) -> bool:
    code = _extract_error_code(exc)
    if code == 504:
        return True
    if isinstance(exc, TimeoutError):
        return True
    type_name = type(exc).__name__.lower()
    if "timeout" in type_name:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("deadline_exceeded", "timed out", "timeout", "deadline expired")
    )


def _is_transient_error(exc: Exception) -> bool:
    code = _extract_error_code(exc)
    if code in PERMANENT_HTTP_CODES:
        return False
    if code in TRANSIENT_HTTP_CODES:
        return True
    if _is_timeout_error(exc):
        return True
    msg = f"{getattr(exc, 'status', '')} {exc}".upper()
    if any(
        token in msg
        for token in ("INVALID_ARGUMENT", "UNAUTHENTICATED", "PERMISSION_DENIED", "API_KEY_INVALID")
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
        )
    )


def _compute_backoff_delay(
    attempt_index: int,
    base_seconds: float,
    max_seconds: float,
) -> float:
    base = max(0.1, base_seconds)
    cap = max(base, max_seconds)
    exp_delay = min(cap, base * (2 ** attempt_index))
    jitter = random.uniform(0.0, min(0.5, 0.25 * base))
    return round(min(cap + jitter, exp_delay + jitter), 2)


def _map_exception_to_app_error(exc: Exception) -> AppError:
    code = _extract_error_code(exc)
    if code in (401, 403):
        return AppError(
            message="AI service authentication failed. Please try again later.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_AUTH_ERROR",
        )
    if code == 400:
        return AppError(
            message="AI analysis request could not be processed. Please try again later.",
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
            message="The AI analysis service is temporarily busy. Please try again shortly.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GEMINI_UNAVAILABLE",
        )
    if _is_timeout_error(exc):
        return AppError(
            message="AI analysis timed out after multiple attempts. Please try again in a moment.",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code="GEMINI_TIMEOUT",
        )
    return AppError(
        message="AI CV analysis could not be completed. Please try again.",
        status_code=status.HTTP_502_BAD_GATEWAY,
        code="GEMINI_API_ERROR" if code is not None else "GEMINI_ERROR",
    )


def analyze_cv_text_with_gemini(cv_text: str) -> Tuple[GeminiCVAnalysis, str]:
    """Call Gemini to extract validated structured CV data.

    Returns (validated_normalized_analysis, model_name_used).
    Retries transient errors (429/503/504/timeouts) with exponential backoff
    before persisting anything to the database, and never retries permanent errors.
    Logs only safe diagnostic metadata (never CV contents, PII, or API keys).
    """
    api_key = settings.GEMINI_API_KEY.strip()
    models_chain = settings.gemini_models_chain
    if not api_key:
        raise AppError(
            message="AI CV analysis is not configured on the server.",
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

    timeout_ms = max(1000, int(settings.GEMINI_TIMEOUT_SECONDS * 1000))
    max_retries = max(0, int(settings.GEMINI_MAX_RETRIES))
    max_attempts = 1 + max_retries
    backoff_base = float(settings.GEMINI_RETRY_BACKOFF_SECONDS)
    backoff_max = float(settings.GEMINI_RETRY_MAX_DELAY_SECONDS)

    # Disable hidden SDK retries (attempts=1) so our retry policy, backoff,
    # logging, and fallback chain are completely deterministic.
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )

    prompt = _build_prompt(cv_text)
    gen_config = types.GenerateContentConfig(
        system_instruction=_SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
        response_schema=GeminiCVAnalysis,
        temperature=0.1,
        # ThinkingLevel.MINIMAL works across Gemini 3 Flash & Flash-Lite models
        # (unlike thinking_budget=0, which returns 400 on gemini-3.5-flash-lite).
        thinking_config=types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.MINIMAL
        ),
    )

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
                    "Gemini CV analysis succeeded (model=%s, attempt=%d/%d, elapsed_ms=%d)",
                    model_name,
                    attempt + 1,
                    max_attempts,
                    elapsed_ms,
                )
                break
            except Exception as exc:
                last_exc = exc
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                err_code = _extract_error_code(exc)
                transient = _is_transient_error(exc)
                safe_type = type(exc).__name__

                logger.warning(
                    "Gemini CV analysis failed (model=%s, attempt=%d/%d, code=%s, "
                    "transient=%s, type=%s, elapsed_ms=%d)",
                    model_name,
                    attempt + 1,
                    max_attempts,
                    err_code,
                    transient,
                    safe_type,
                    elapsed_ms,
                )

                if not transient:
                    raise _map_exception_to_app_error(exc) from exc

                if attempt < max_retries:
                    delay = _compute_backoff_delay(attempt, backoff_base, backoff_max)
                    logger.info(
                        "Retrying Gemini CV analysis (model=%s, next_attempt=%d/%d, delay_s=%.2f)",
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
                "Gemini model %s exhausted retries; trying configured fallback model %s",
                model_name,
                models_chain[model_idx + 1],
            )

    if response is None:
        if last_exc is not None:
            raise _map_exception_to_app_error(last_exc) from last_exc
        raise AppError(
            message="AI CV analysis could not be completed. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_ERROR",
        )

    raw_output = (getattr(response, "text", None) or "").strip()
    if not raw_output:
        raise AppError(
            message="AI analysis returned an empty response. No skills were saved.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_EMPTY_RESPONSE",
        )

    try:
        parsed_json = json.loads(raw_output)
        validated = GeminiCVAnalysis.model_validate(parsed_json)
    except (json.JSONDecodeError, ValidationError) as exc:
        logger.warning(
            "Invalid structured output from Gemini (model=%s, type=%s)",
            chosen_model,
            type(exc).__name__,
        )
        raise AppError(
            message="AI analysis returned an invalid response format. No skills were saved.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_INVALID_OUTPUT",
        ) from exc

    model_used = getattr(response, "model_version", None) or chosen_model
    return _normalize_analysis(validated), str(model_used)
