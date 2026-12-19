"""Gemini generator for Phase 3 HR job-based 30-MCQ assessments (backend-only).

Reuses the shared `gemini_client` retry/timeout/fallback infrastructure and
`gemini_mcq_service` option/skill helpers. Strictly enforces:
- Exactly 30 unique MCQs for a full template generation.
- Every required job skill covered.
- Difficulty calibrated to optional job experience_level.
- Unicode-aware stem normalization for duplicate detection.
- Single-question AI replacement avoiding all existing stems in the template.
"""

import logging
import random
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from fastapi import status

from app.core.errors import AppError
from app.schemas.assessment import DifficultyLevel
from app.schemas.job_assessment import JOB_ASSESSMENT_QUESTION_COUNT
from app.services.gemini_client import generate_structured_with_gemini
from app.services.gemini_mcq_service import (
    _OPTION_LETTERS,
    _WireMCQBatch,
    _normalize_option_text,
    _shuffle_options,
    compute_skill_distribution,
)
from app.services.skill_normalizer import normalize_skill

logger = logging.getLogger(__name__)

_RNG = random.SystemRandom()
# Unicode-aware alphanumeric tokenizer (matches PostgreSQL normalize_question_stem).
_UNICODE_NON_ALNUM_RE = re.compile(r"[^\w]+", re.UNICODE)

_EXPERIENCE_DIFFICULTY_RATIOS: Dict[str, Tuple[int, int, int]] = {
    # (Beginner, Intermediate, Advanced) summing to 30
    "Entry / Intern": (15, 12, 3),
    "Junior": (9, 14, 7),
    "Mid-Level": (4, 15, 11),
    "Senior": (0, 12, 18),
}

_JOB_SYSTEM_INSTRUCTION = (
    "You are an expert technical hiring assessment author for SkillProof. "
    "Generate clear, practical, job-relevant multiple-choice questions (MCQs) "
    "to evaluate candidates for a specific job posting. "
    "Follow the exact requested question count, skill assignments, and difficulty "
    "levels strictly. Every question MUST have:\n"
    "- Exactly 4 distinct options labeled A, B, C, and D\n"
    "- Exactly ONE unambiguously correct option\n"
    "- A concise 1-2 sentence explanation of why the correct option is right\n"
    "- No duplicate or near-duplicate questions\n"
    "- No trick wording, 'all of the above', or 'none of the above' options\n"
    "Return strictly valid JSON matching the requested schema."
)


def normalize_unicode_stem(text: str) -> str:
    return _UNICODE_NON_ALNUM_RE.sub(" ", (text or "").replace("_", " ").lower()).strip()


def _experience_difficulty_distribution(
    total_questions: int,
    experience_level: Optional[str],
) -> Dict[DifficultyLevel, int]:
    if total_questions == JOB_ASSESSMENT_QUESTION_COUNT:
        b, i, a = _EXPERIENCE_DIFFICULTY_RATIOS.get(
            experience_level or "Junior",
            (9, 14, 7),
        )
        return {"Beginner": b, "Intermediate": i, "Advanced": a}

    # Proportional fallback for non-30 batches
    b = max(0, round(total_questions * 0.3))
    a = max(0, round(total_questions * 0.25))
    i = max(0, total_questions - b - a)
    return {"Beginner": b, "Intermediate": i, "Advanced": a}


def _build_job_blueprint(
    skills: List[Tuple[str, str]],
    total_questions: int,
    experience_level: Optional[str],
) -> List[Tuple[str, DifficultyLevel]]:
    skill_dist = compute_skill_distribution(skills, total_questions)
    diff_dist = _experience_difficulty_distribution(total_questions, experience_level)

    diffs_expanded: List[DifficultyLevel] = []
    for level in ("Beginner", "Intermediate", "Advanced"):
        diffs_expanded.extend([level] * diff_dist[level])  # type: ignore[arg-type]

    ordered_skills: List[str] = []
    remaining = dict(skill_dist)
    skill_keys = list(skill_dist.keys())
    while any(v > 0 for v in remaining.values()):
        for sk in skill_keys:
            if remaining[sk] > 0:
                ordered_skills.append(sk)
                remaining[sk] -= 1

    return [(skill, diffs_expanded[idx]) for idx, skill in enumerate(ordered_skills)]


def _validate_single_mcq_fields(
    raw_question: str,
    raw_options: List[Any],
    raw_correct: str,
    raw_explanation: str,
    seen_stems: set[str],
) -> Tuple[str, List[Dict[str, str]], str, str]:
    q_text = " ".join((raw_question or "").split()).strip()
    if len(q_text) < 10:
        raise ValueError("Generated question text is too short.")

    stem = normalize_unicode_stem(q_text)
    if not stem or stem in seen_stems:
        raise ValueError("Duplicate question detected.")

    opts_clean: List[Dict[str, str]] = []
    seen_keys = set()
    seen_texts = set()
    for opt in raw_options or []:
        key = (opt.key if hasattr(opt, "key") else str(opt.get("key", ""))).strip().upper()
        text = (opt.text if hasattr(opt, "text") else str(opt.get("text", ""))).strip()
        text = " ".join(text.split())
        if key not in _OPTION_LETTERS or key in seen_keys:
            raise ValueError("Each question must have four options labeled A, B, C, and D.")
        if not text:
            raise ValueError("Option text cannot be empty.")
        norm_opt = _normalize_option_text(text)
        if norm_opt in seen_texts:
            raise ValueError("All four options must be distinct.")
        if any(bad in norm_opt for bad in ("all of the above", "none of the above")):
            raise ValueError("Disallowed 'all/none of the above' option detected.")
        seen_keys.add(key)
        seen_texts.add(norm_opt)
        opts_clean.append({"key": key, "text": text})

    if len(opts_clean) != 4:
        raise ValueError("Each question must have exactly four options.")

    correct = (raw_correct or "").strip().upper()
    if correct not in _OPTION_LETTERS:
        raise ValueError("Invalid correct_option letter.")

    shuffled_opts, mapped_correct = _shuffle_options(opts_clean, correct)
    explanation = " ".join((raw_explanation or "").split()).strip()[:1000]
    seen_stems.add(stem)
    return q_text, shuffled_opts, mapped_correct, explanation


def generate_job_assessment_mcqs(
    *,
    job_title: str,
    job_description: str,
    required_skills: List[str],
    experience_level: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """Generate and strictly validate exactly 30 unique MCQs for an HR job template."""
    deduped_skills: List[Tuple[str, str]] = []
    seen_keys = set()
    for raw_name in required_skills:
        norm_key, _ = normalize_skill(raw_name)
        display = " ".join(str(raw_name).split()).strip()
        if not norm_key or not display or norm_key in seen_keys:
            continue
        seen_keys.add(norm_key)
        deduped_skills.append((norm_key, display))

    if not deduped_skills:
        raise AppError(
            message="At least one required skill is needed to generate an assessment.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="REQUIRED_SKILLS_EMPTY",
        )
    if len(deduped_skills) > JOB_ASSESSMENT_QUESTION_COUNT:
        raise AppError(
            message=f"A 30-question assessment supports at most {JOB_ASSESSMENT_QUESTION_COUNT} required skills.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TOO_MANY_REQUIRED_SKILLS",
        )

    blueprint = _build_job_blueprint(
        deduped_skills,
        JOB_ASSESSMENT_QUESTION_COUNT,
        experience_level,
    )
    skill_lookup = {norm_key: display for norm_key, display in deduped_skills}
    expected_skill_counts = Counter(skill for skill, _ in blueprint)

    blueprint_lines = "\n".join(
        f"{idx + 1}. skill=\"{skill}\", difficulty=\"{level}\""
        for idx, (skill, level) in enumerate(blueprint)
    )
    desc_excerpt = " ".join((job_description or "").split())[:1500]
    prompt = (
        f"Generate EXACTLY {JOB_ASSESSMENT_QUESTION_COUNT} unique technical MCQs "
        f"for hiring candidates for this job:\n"
        f"- Job Title: {job_title}\n"
        f"- Experience Level: {experience_level or 'Junior (default)'}\n"
        f"- Role Summary: {desc_excerpt}\n\n"
        "FOLLOW THIS EXACT QUESTION BLUEPRINT (one item per line, in order):\n"
        f"{blueprint_lines}\n\n"
        "Rules:\n"
        "1. Calibrate depth to both the job experience level and each item's assigned difficulty.\n"
        "2. Each question MUST have exactly 4 distinct options labeled A, B, C, and D.\n"
        "3. Exactly one option is unambiguously correct (`correct_option`).\n"
        "4. Include a clear 1-2 sentence `explanation`.\n"
        "5. Do NOT repeat concepts or questions.\n"
        "6. Copy each item's exact `skill` and `difficulty` values from the blueprint."
    )

    parsed_batch, model_used = generate_structured_with_gemini(
        prompt=prompt,
        response_schema=_WireMCQBatch,
        system_instruction=_JOB_SYSTEM_INSTRUCTION,
        temperature=0.35,
        operation_label="AI job assessment generation",
    )

    items = parsed_batch.questions
    if len(items) != JOB_ASSESSMENT_QUESTION_COUNT:
        raise AppError(
            message=(
                f"AI generated {len(items)} questions instead of {JOB_ASSESSMENT_QUESTION_COUNT}. "
                "Please try regenerating."
            ),
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="AI_INVALID_QUESTION_COUNT",
        )

    prepared: List[Dict[str, Any]] = []
    seen_stems: set[str] = set()
    actual_skill_counts: Counter = Counter()
    actual_diff_counts: Counter = Counter()

    try:
        for idx, item in enumerate(items):
            slot_skill, slot_diff = blueprint[idx]
            norm_key, _ = normalize_skill(item.skill)
            canonical_skill = skill_lookup.get(norm_key) or slot_skill
            canonical_key, _ = normalize_skill(canonical_skill)

            raw_diff = (item.difficulty or "").strip().capitalize()
            difficulty: DifficultyLevel = (
                raw_diff if raw_diff in ("Beginner", "Intermediate", "Advanced") else slot_diff  # type: ignore[assignment]
            )

            q_text, shuffled_opts, mapped_correct, explanation = _validate_single_mcq_fields(
                item.question,
                item.options,
                item.correct_option,
                item.explanation,
                seen_stems,
            )
            actual_skill_counts[canonical_skill] += 1
            actual_diff_counts[difficulty] += 1
            prepared.append(
                {
                    "skill_name": canonical_skill,
                    "normalized_skill_key": canonical_key,
                    "difficulty": difficulty,
                    "question_text": q_text,
                    "options": shuffled_opts,
                    "correct_option": mapped_correct,
                    "explanation": explanation,
                    "source": "ai_generated",
                }
            )
    except ValueError as exc:
        logger.warning("Job MCQ validation failed: %s", exc)
        raise AppError(
            message=f"Generated questions failed quality checks ({exc}). Please regenerate.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="AI_INVALID_MCQ_OUTPUT",
        ) from exc

    # Ensure every required skill is covered at least once
    missing_skills = [s for s in expected_skill_counts if actual_skill_counts.get(s, 0) == 0]
    if missing_skills:
        raise AppError(
            message=f"Generated assessment missed required skills: {', '.join(missing_skills)}. Please regenerate.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="AI_MISSING_SKILL_COVERAGE",
        )

    logger.info(
        "Validated %d job assessment MCQs (model=%s, skills=%d, diffs=%s)",
        len(prepared),
        model_used,
        len(actual_skill_counts),
        dict(actual_diff_counts),
    )
    return prepared, model_used


def generate_single_replacement_mcq(
    *,
    job_title: str,
    job_description: str,
    target_skill: str,
    target_difficulty: DifficultyLevel,
    experience_level: Optional[str],
    existing_questions: List[str],
    guidance: Optional[str] = None,
) -> Tuple[Dict[str, Any], str]:
    """Generate a single replacement MCQ avoiding all existing question stems."""
    avoid_list = "\n".join(f"- {q[:180]}" for q in existing_questions[:30])
    guidance_line = f"\nRecruiter guidance: {guidance.strip()}\n" if guidance and guidance.strip() else ""
    desc_excerpt = " ".join((job_description or "").split())[:900]
    prompt = (
        f"Generate EXACTLY 1 unique technical MCQ for this job posting:\n"
        f"- Job Title: {job_title}\n"
        f"- Experience Level: {experience_level or 'Junior'}\n"
        f"- Role Summary: {desc_excerpt}\n"
        f"- Required Skill: {target_skill}\n"
        f"- Target Difficulty: {target_difficulty}\n"
        f"{guidance_line}\n"
        "AVOID repeating any of these existing questions:\n"
        f"{avoid_list}\n\n"
        "Return 1 MCQ with exact `skill`, `difficulty`, 4 distinct options (A, B, C, D), "
        "one valid `correct_option`, and a concise `explanation`."
    )

    batch, model_used = generate_structured_with_gemini(
        prompt=prompt,
        response_schema=_WireMCQBatch,
        system_instruction=_JOB_SYSTEM_INSTRUCTION,
        temperature=0.45,
        operation_label="AI question replacement",
    )
    if not batch.questions:
        raise AppError(
            message="AI did not return a replacement question. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="AI_INVALID_MCQ_OUTPUT",
        )

    item = batch.questions[0]
    seen_stems = {normalize_unicode_stem(q) for q in existing_questions if q}
    try:
        q_text, shuffled_opts, mapped_correct, explanation = _validate_single_mcq_fields(
            item.question,
            item.options,
            item.correct_option,
            item.explanation,
            seen_stems,
        )
    except ValueError as exc:
        raise AppError(
            message=f"Replacement question failed validation ({exc}). Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="AI_INVALID_MCQ_OUTPUT",
        ) from exc

    norm_key, _ = normalize_skill(target_skill)
    return (
        {
            "skill_name": target_skill.strip(),
            "normalized_skill_key": norm_key,
            "difficulty": target_difficulty,
            "question_text": q_text,
            "options": shuffled_opts,
            "correct_option": mapped_correct,
            "explanation": explanation,
            "source": "ai_replaced",
        },
        model_used,
    )
