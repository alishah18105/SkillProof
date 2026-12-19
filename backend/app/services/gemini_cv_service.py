"""Gemini structured CV analysis service (backend-only).

Delegates retry, timeout, fallback model chain, validation, and safe logging
to the shared `gemini_client` helper.
"""

from typing import List, Tuple

from app.schemas.skills import GeminiCVAnalysis, GeminiExtractedSkill
from app.services.gemini_client import generate_structured_with_gemini
from app.services.skill_normalizer import (
    CANONICAL_CATEGORIES,
    normalize_category,
    normalize_skill,
)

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
    """
    validated, model_used = generate_structured_with_gemini(
        prompt=_build_prompt(cv_text),
        system_instruction=_SYSTEM_INSTRUCTION,
        response_schema=GeminiCVAnalysis,
        operation_label="AI CV analysis",
        temperature=0.1,
    )
    return _normalize_analysis(validated), model_used
