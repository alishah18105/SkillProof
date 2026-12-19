"""Gemini structured CV analysis service (backend-only).

Uses the existing `google-genai` SDK, `GEMINI_API_KEY`, and `GEMINI_MODEL`.
Strictly validates responses with Pydantic and never invents unsupported skills.
"""

import json
import logging
from typing import Dict, List, Tuple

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


def analyze_cv_text_with_gemini(cv_text: str) -> Tuple[GeminiCVAnalysis, str]:
    """Call Gemini to extract validated structured CV data.

    Returns (validated_normalized_analysis, model_name_used).
    Raises structured AppError on missing key, API errors, timeouts, rate limits,
    or invalid/incomplete JSON.
    """
    api_key = settings.GEMINI_API_KEY.strip()
    model = settings.GEMINI_MODEL.strip() or "gemini-3.6-flash"
    if not api_key:
        raise AppError(
            message="AI CV analysis is not configured on the server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GEMINI_NOT_CONFIGURED",
        )

    try:
        from google import genai
        from google.genai import errors as genai_errors
        from google.genai import types
    except ImportError as exc:
        raise AppError(
            message="Gemini SDK (google-genai) is not installed on the server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GEMINI_SDK_MISSING",
        ) from exc

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=60000),
        )
        response = client.models.generate_content(
            model=model,
            contents=_build_prompt(cv_text),
            config=types.GenerateContentConfig(
                system_instruction=_SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_schema=GeminiCVAnalysis,
                temperature=0.1,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
    except genai_errors.APIError as exc:
        code = getattr(exc, "code", None)
        safe_msg = _redact(str(exc), api_key)
        logger.warning("Gemini CV analysis API error (code=%s): %s", code, safe_msg[:300])
        if code in (401, 403):
            raise AppError(
                message="AI service authentication failed. Please try again later.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GEMINI_AUTH_ERROR",
            ) from exc
        if code == 429:
            raise AppError(
                message="AI service rate limit reached. Please wait a moment and retry.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="GEMINI_RATE_LIMITED",
            ) from exc
        if code == 503:
            raise AppError(
                message="The AI analysis service is temporarily busy. Please try again shortly.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="GEMINI_UNAVAILABLE",
            ) from exc
        if code == 504:
            raise AppError(
                message="AI analysis timed out. Please try again in a moment.",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                code="GEMINI_TIMEOUT",
            ) from exc
        raise AppError(
            message="AI CV analysis failed unexpectedly. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_API_ERROR",
        ) from exc
    except Exception as exc:
        safe_msg = _redact(str(exc), api_key)
        logger.warning("Gemini CV analysis error (%s): %s", type(exc).__name__, safe_msg[:300])
        if "timeout" in safe_msg.lower() or isinstance(exc, TimeoutError):
            raise AppError(
                message="AI analysis timed out. Please try again.",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                code="GEMINI_TIMEOUT",
            ) from exc
        raise AppError(
            message="AI CV analysis could not be completed. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_ERROR",
        ) from exc

    raw_output = (getattr(response, "text", None) or "").strip()
    if not raw_output:
        raise AppError(
            message="AI analysis returned an empty response. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_EMPTY_RESPONSE",
        )

    try:
        parsed_json = json.loads(raw_output)
        validated = GeminiCVAnalysis.model_validate(parsed_json)
    except (json.JSONDecodeError, ValidationError) as exc:
        logger.warning("Invalid structured output from Gemini: %s", type(exc).__name__)
        raise AppError(
            message="AI analysis returned an invalid response format. No skills were saved.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GEMINI_INVALID_OUTPUT",
        ) from exc

    model_used = getattr(response, "model_version", None) or model
    return _normalize_analysis(validated), str(model_used)
