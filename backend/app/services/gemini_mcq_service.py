"""Gemini MCQ generation and strict pre-persistence validator (backend-only).

Uses the shared `gemini_client` retry/timeout/fallback infrastructure.
Validates exact count, skill coverage, difficulty distribution, 4 distinct
options, single valid answer key, and zero duplicate questions BEFORE any
records are saved to Supabase. Shuffles answer options before storage.
"""

import logging
import random
import re
from collections import Counter
from typing import Any, Dict, List, Tuple

from fastapi import status
from pydantic import BaseModel

from app.core.errors import AppError
from app.schemas.assessment import (
    DifficultyChoice,
    DifficultyLevel,
    GeminiMCQBatch,
)
from app.services.gemini_client import generate_structured_with_gemini
from app.services.skill_normalizer import normalize_skill

logger = logging.getLogger(__name__)

_OPTION_LETTERS: Tuple[str, ...] = ("A", "B", "C", "D")
_PUNCT_RE = re.compile(r"[^a-z0-9]+")
_RNG = random.SystemRandom()


# Lightweight wire schema passed to Gemini's finite-state grammar compiler.
# Avoids min_length/max_length constraints that trigger 400 "too many states".
# Strict validation is enforced in Python via GeminiMCQBatch + validate_and_prepare_mcqs.
class _WireMCQOption(BaseModel):
    key: str
    text: str


class _WireMCQItem(BaseModel):
    skill: str
    difficulty: str
    question: str
    options: List[_WireMCQOption]
    correct_option: str
    explanation: str


class _WireMCQBatch(BaseModel):
    questions: List[_WireMCQItem]

_SYSTEM_INSTRUCTION = (
    "You are an expert technical assessment author for SkillProof. "
    "Generate clear, unambiguous, practical multiple-choice questions (MCQs) "
    "for student self-assessment. "
    "Follow the exact requested question count, per-skill counts, and difficulty "
    "distribution strictly. "
    "Every question MUST have:\n"
    "- Exactly 4 distinct options labeled A, B, C, and D\n"
    "- Exactly ONE unambiguously correct option\n"
    "- A concise explanation of why the correct option is right\n"
    "- No duplicate or near-duplicate questions\n"
    "- Accurate canonical skill names matching the requested list\n"
    "- No trick wording, 'all of the above', or 'none of the above' options\n"
    "Return strictly valid JSON matching the requested schema."
)


def _normalize_stem(text: str) -> str:
    return _PUNCT_RE.sub(" ", text.lower()).strip()


def _normalize_option_text(text: str) -> str:
    return " ".join(text.lower().split()).strip()


def compute_skill_distribution(
    skills: List[Tuple[str, str]],
    total_questions: int,
) -> Dict[str, int]:
    """Distribute questions evenly across skills, ensuring every skill is covered."""
    count = len(skills)
    if count <= 0:
        raise ValueError("At least one skill is required.")
    base, remainder = divmod(total_questions, count)
    dist: Dict[str, int] = {}
    for idx, (_key, display_name) in enumerate(skills):
        dist[display_name] = base + (1 if idx < remainder else 0)
    return dist


def compute_difficulty_distribution(
    total_questions: int,
    difficulty: DifficultyChoice,
) -> Dict[DifficultyLevel, int]:
    """Return exact target counts per difficulty level."""
    if difficulty in ("Beginner", "Intermediate", "Advanced"):
        return {difficulty: total_questions}  # type: ignore[dict-item]

    # Balanced Mixed distribution: ~30% Beginner, ~40% Intermediate, ~30% Advanced
    beginner = (total_questions * 3) // 10
    advanced = (total_questions * 3) // 10
    intermediate = total_questions - beginner - advanced
    return {
        "Beginner": beginner,
        "Intermediate": intermediate,
        "Advanced": advanced,
    }


def compute_question_blueprint(
    skill_distribution: Dict[str, int],
    difficulty_distribution: Dict[DifficultyLevel, int],
) -> List[Tuple[str, DifficultyLevel]]:
    """Build an exact ordered (skill, difficulty) slot list so Gemini follows it 1:1."""
    diffs_expanded: List[DifficultyLevel] = []
    for level in ("Beginner", "Intermediate", "Advanced"):
        cnt = difficulty_distribution.get(level, 0)  # type: ignore[arg-type]
        if cnt > 0:
            diffs_expanded.extend([level] * cnt)  # type: ignore[list-item]

    # Interleave skills so every skill receives a balanced mix of difficulties
    ordered_skills: List[str] = []
    remaining = dict(skill_distribution)
    skill_keys = list(skill_distribution.keys())
    while any(v > 0 for v in remaining.values()):
        for sk in skill_keys:
            if remaining[sk] > 0:
                ordered_skills.append(sk)
                remaining[sk] -= 1

    blueprint: List[Tuple[str, DifficultyLevel]] = [
        (skill, diffs_expanded[idx]) for idx, skill in enumerate(ordered_skills)
    ]
    return blueprint


def _build_mcq_prompt(
    skill_distribution: Dict[str, int],
    difficulty_distribution: Dict[DifficultyLevel, int],
    total_questions: int,
) -> str:
    blueprint = compute_question_blueprint(skill_distribution, difficulty_distribution)
    blueprint_lines = "\n".join(
        f"{i + 1}. skill=\"{skill}\", difficulty=\"{level}\""
        for i, (skill, level) in enumerate(blueprint)
    )
    return (
        f"Generate EXACTLY {total_questions} unique technical MCQs for a student "
        "self-assessment.\n\n"
        "FOLLOW THIS EXACT QUESTION BLUEPRINT (one item per line, in order):\n"
        f"{blueprint_lines}\n\n"
        "Quality rules:\n"
        "1. Every question tests real understanding appropriate to its assigned difficulty "
        "(Beginner = fundamentals/syntax/concepts, Intermediate = applied usage/patterns, "
        "Advanced = edge cases/architecture/optimization/debugging).\n"
        "2. Each question has exactly 4 distinct options with keys A, B, C, D.\n"
        "3. Exactly one option is correct (`correct_option`).\n"
        "4. Include a clear 1-2 sentence `explanation` of the correct answer.\n"
        "5. Do NOT repeat questions or concepts.\n"
        "6. Copy each item's exact `skill` and `difficulty` values from the blueprint above."
    )


def _shuffle_options(
    options: List[Dict[str, str]], correct_letter: str
) -> Tuple[List[Dict[str, str]], str]:
    """Shuffle 4 options and remap the correct letter accurately."""
    correct_text = None
    texts: List[str] = []
    for opt in options:
        if opt["key"] == correct_letter:
            correct_text = opt["text"]
        texts.append(opt["text"])

    if correct_text is None or len(texts) != 4:
        raise ValueError("Invalid option structure during shuffle.")

    indices = [0, 1, 2, 3]
    _RNG.shuffle(indices)

    shuffled: List[Dict[str, str]] = []
    new_correct = "A"
    for new_pos, old_idx in enumerate(indices):
        letter = _OPTION_LETTERS[new_pos]
        raw_opt = options[old_idx]
        shuffled.append({"key": letter, "text": raw_opt["text"]})
        if raw_opt["key"] == correct_letter:
            new_correct = letter

    return shuffled, new_correct


def validate_and_prepare_mcqs(
    batch: GeminiMCQBatch,
    *,
    requested_skills: List[Tuple[str, str]],
    skill_distribution: Dict[str, int],
    difficulty_distribution: Dict[DifficultyLevel, int],
    total_questions: int,
    shuffle: bool = True,
) -> List[Dict[str, Any]]:
    """Strictly validate Gemini MCQ output and shuffle options before DB save.

    Raises ValueError on any structural, uniqueness, skill, or difficulty mismatch.
    """
    if len(batch.questions) != total_questions:
        raise ValueError(
            f"Expected {total_questions} questions, received {len(batch.questions)}."
        )

    allowed_by_key = {key: name for key, name in requested_skills}
    expected_skill_counts = {
        normalize_skill(name)[0]: count for name, count in skill_distribution.items()
    }
    actual_skill_counts: Counter[str] = Counter()
    actual_diff_counts: Counter[str] = Counter()
    seen_stems = set()
    prepared: List[Dict[str, Any]] = []

    for idx, item in enumerate(batch.questions):
        norm_key, _ = normalize_skill(item.skill)
        if norm_key not in allowed_by_key:
            raise ValueError(
                f"Question {idx + 1} references unrequested skill '{item.skill}'."
            )
        canonical_skill = allowed_by_key[norm_key]
        actual_skill_counts[norm_key] += 1
        actual_diff_counts[item.difficulty] += 1

        stem = item.question.strip()
        norm_stem = _normalize_stem(stem)
        if len(norm_stem) < 10:
            raise ValueError(f"Question {idx + 1} text is too short.")
        if norm_stem in seen_stems:
            raise ValueError(f"Duplicate question detected at position {idx + 1}.")
        seen_stems.add(norm_stem)

        # Validate 4 distinct options labeled A, B, C, D
        if len(item.options) != 4:
            raise ValueError(f"Question {idx + 1} does not have exactly 4 options.")

        opt_keys = {opt.key for opt in item.options}
        if opt_keys != {"A", "B", "C", "D"}:
            raise ValueError(f"Question {idx + 1} options must use keys A, B, C, D.")

        raw_options = [
            {"key": opt.key, "text": opt.text.strip()}
            for opt in sorted(item.options, key=lambda o: o.key)
        ]
        norm_opt_texts = [_normalize_option_text(o["text"]) for o in raw_options]
        if any(not t for t in norm_opt_texts):
            raise ValueError(f"Question {idx + 1} contains an empty option.")
        if len(set(norm_opt_texts)) != 4:
            raise ValueError(f"Question {idx + 1} contains duplicate answer options.")

        if item.correct_option not in _OPTION_LETTERS:
            raise ValueError(f"Question {idx + 1} has invalid correct_option.")

        if shuffle:
            final_options, final_correct = _shuffle_options(
                raw_options, item.correct_option
            )
        else:
            final_options, final_correct = raw_options, item.correct_option

        prepared.append(
            {
                "skill_name": canonical_skill,
                "normalized_skill_key": norm_key,
                "difficulty": item.difficulty,
                "question_text": stem,
                "options": final_options,
                "correct_option": final_correct,
                "explanation": item.explanation.strip()[:600],
            }
        )

    # Enforce exact skill coverage & distribution
    for skill_key, expected_cnt in expected_skill_counts.items():
        if actual_skill_counts[skill_key] != expected_cnt:
            raise ValueError(
                f"Skill distribution mismatch for '{skill_key}': "
                f"expected {expected_cnt}, got {actual_skill_counts[skill_key]}."
            )

    # Enforce exact difficulty distribution
    for level, expected_cnt in difficulty_distribution.items():
        if actual_diff_counts[level] != expected_cnt:
            raise ValueError(
                f"Difficulty distribution mismatch for '{level}': "
                f"expected {expected_cnt}, got {actual_diff_counts[level]}."
            )

    # Shuffle question order so skills and difficulties are interleaved naturally
    if shuffle:
        _RNG.shuffle(prepared)

    return prepared


def generate_mcqs_with_gemini(
    *,
    requested_skills: List[Tuple[str, str]],
    question_count: int,
    difficulty: DifficultyChoice,
    max_validation_attempts: int = 2,
) -> Tuple[List[Dict[str, Any]], str]:
    """Generate, strictly validate, and shuffle MCQs for a self-assessment.

    Returns (validated_question_dicts, model_name_used).
    Raises AppError without saving anything if generation or validation fails.
    """
    skill_dist = compute_skill_distribution(requested_skills, question_count)
    diff_dist = compute_difficulty_distribution(question_count, difficulty)
    prompt = _build_mcq_prompt(skill_dist, diff_dist, question_count)

    # Give larger assessments slightly more room while staying proxy-safe
    timeout_s = 35.0 if question_count >= 25 else 30.0
    max_tokens = min(16384, max(4096, question_count * 450))

    last_validation_error: Exception | None = None
    for attempt in range(max(1, max_validation_attempts)):
        wire_batch, model_used = generate_structured_with_gemini(
            prompt=prompt,
            system_instruction=_SYSTEM_INSTRUCTION,
            response_schema=_WireMCQBatch,
            operation_label="AI question generation",
            temperature=0.35,
            timeout_seconds=timeout_s,
            max_output_tokens=max_tokens,
        )
        try:
            batch = GeminiMCQBatch.model_validate(wire_batch.model_dump())
            prepared = validate_and_prepare_mcqs(
                batch,
                requested_skills=requested_skills,
                skill_distribution=skill_dist,
                difficulty_distribution=diff_dist,
                total_questions=question_count,
                shuffle=True,
            )
            logger.info(
                "MCQ batch validated (model=%s, questions=%d, skills=%d, validation_attempt=%d)",
                model_used,
                question_count,
                len(requested_skills),
                attempt + 1,
            )
            return prepared, model_used
        except ValueError as exc:
            last_validation_error = exc
            logger.warning(
                "MCQ batch failed validation (attempt=%d/%d): %s",
                attempt + 1,
                max_validation_attempts,
                str(exc)[:200],
            )

    raise AppError(
        message=(
            "Generated questions did not pass quality validation. "
            "No assessment was created. Please try again."
        ),
        status_code=status.HTTP_502_BAD_GATEWAY,
        code="ASSESSMENT_GENERATION_INVALID",
        details={"reason": str(last_validation_error)[:200]} if last_validation_error else {},
    )
