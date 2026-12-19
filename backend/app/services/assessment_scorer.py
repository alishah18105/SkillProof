"""Deterministic MCQ scoring and rule-based feedback generator.

Never calls an LLM to compute scores or post-submission recommendations.
"""

from collections import defaultdict
from typing import Any, Dict, List, Tuple

from app.schemas.assessment import RecommendationItem, SkillPerformanceItem

STRENGTH_THRESHOLD = 80.0
DEVELOPING_THRESHOLD = 50.0


def score_assessment_deterministically(
    questions: List[Dict[str, Any]],
    submitted_answers: Dict[str, str],
) -> Dict[str, Any]:
    """Compute exact score, per-skill breakdown, strengths, weaknesses, and guidance.

    Each entry in `questions` must contain:
      id, skill_name, normalized_skill_key, difficulty, correct_option
    `submitted_answers` maps question_id -> selected_option ('A'..'D').
    """
    total = len(questions)
    if total == 0:
        raise ValueError("Cannot score an assessment with zero questions.")

    correct_total = 0
    skill_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "skill_name": "",
            "normalized_key": "",
            "total": 0,
            "correct": 0,
            "missed_difficulties": set(),
        }
    )

    for q in questions:
        qid = str(q["id"])
        selected = submitted_answers[qid]
        is_correct = selected == str(q["correct_option"]).upper()
        if is_correct:
            correct_total += 1

        norm_key = str(q["normalized_skill_key"])
        bucket = skill_stats[norm_key]
        bucket["skill_name"] = str(q["skill_name"])
        bucket["normalized_key"] = norm_key
        bucket["total"] += 1
        if is_correct:
            bucket["correct"] += 1
        else:
            bucket["missed_difficulties"].add(str(q.get("difficulty") or "Intermediate"))

    incorrect_total = total - correct_total
    overall_score = round((correct_total / total) * 100.0, 2)

    breakdown: List[SkillPerformanceItem] = []
    strengths: List[str] = []
    weaknesses: List[str] = []
    recommendations: List[RecommendationItem] = []
    breakdown_map: Dict[str, Any] = {}

    for bucket in skill_stats.values():
        s_total = bucket["total"]
        s_correct = bucket["correct"]
        s_incorrect = s_total - s_correct
        pct = round((s_correct / s_total) * 100.0, 2) if s_total > 0 else 0.0
        skill_name = bucket["skill_name"]
        missed_diffs = sorted(bucket["missed_difficulties"])

        if pct >= STRENGTH_THRESHOLD:
            level = "strength"
            strengths.append(skill_name)
        elif pct >= DEVELOPING_THRESHOLD:
            level = "developing"
        else:
            level = "weakness"
            weaknesses.append(skill_name)

        item = SkillPerformanceItem(
            skill_name=skill_name,
            normalized_key=bucket["normalized_key"],
            total=s_total,
            correct=s_correct,
            incorrect=s_incorrect,
            percentage=pct,
            level=level,  # type: ignore[arg-type]
        )
        breakdown.append(item)
        breakdown_map[skill_name] = {
            "normalized_key": bucket["normalized_key"],
            "total": s_total,
            "correct": s_correct,
            "incorrect": s_incorrect,
            "percentage": pct,
            "level": level,
        }

        recommendations.append(
            _build_recommendation(skill_name, pct, level, missed_diffs)
        )

    # Order breakdown consistently (highest percentage first for clear readability)
    breakdown.sort(key=lambda x: (-x.percentage, x.skill_name.lower()))
    strengths.sort(key=lambda name: (-breakdown_map[name]["percentage"], name.lower()))
    weaknesses.sort(key=lambda name: (breakdown_map[name]["percentage"], name.lower()))
    recommendations.sort(
        key=lambda r: (
            {"high": 0, "medium": 1, "low": 2}[r.priority],
            breakdown_map[r.skill_name]["percentage"],
            r.skill_name.lower(),
        )
    )

    summary_note = _build_summary_feedback(overall_score, strengths, weaknesses)

    return {
        "total_questions": total,
        "correct_count": correct_total,
        "incorrect_count": incorrect_total,
        "overall_score": overall_score,
        "skill_breakdown": [b.model_dump() for b in breakdown],
        "skill_breakdown_map": breakdown_map,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "recommendations": [r.model_dump() for r in recommendations],
        "ai_feedback": summary_note,
    }


def _build_recommendation(
    skill_name: str,
    percentage: float,
    level: str,
    missed_difficulties: List[str],
) -> RecommendationItem:
    diff_text = ", ".join(missed_difficulties) if missed_difficulties else "mixed"
    if level == "weakness":
        return RecommendationItem(
            skill_name=skill_name,
            priority="high",
            message=(
                f"You scored {percentage:.0f}% on {skill_name} self-assessment questions "
                f"(missed {diff_text} items). Revisit core fundamentals before taking "
                "job-assigned assessments."
            ),
            suggested_action=(
                f"Review official {skill_name} documentation and missed explanations below, "
                "practice small hands-on exercises, then retake a focused 10-question quiz."
            ),
        )
    if level == "developing":
        return RecommendationItem(
            skill_name=skill_name,
            priority="medium",
            message=(
                f"You scored {percentage:.0f}% on {skill_name}. Solid foundation, with "
                f"room to strengthen {diff_text} concepts."
            ),
            suggested_action=(
                f"Focus on the {skill_name} explanations you missed and apply those patterns "
                "in a mini project to move above 80%."
            ),
        )
    return RecommendationItem(
        skill_name=skill_name,
        priority="low",
        message=(
            f"Strong self-assessment performance on {skill_name} ({percentage:.0f}%). "
            "Remember: self-assessments are practice only and do not constitute formal certification."
        ),
        suggested_action=(
            f"Maintain confidence in {skill_name} by trying a higher difficulty self-assessment "
            "or tackling real-world problems."
        ),
    )


def _build_summary_feedback(
    overall_score: float,
    strengths: List[str],
    weaknesses: List[str],
) -> str:
    parts: List[str] = [f"Self-assessment score: {overall_score:.1f}%."]
    if strengths:
        parts.append(f"Strong areas: {', '.join(strengths)}.")
    if weaknesses:
        parts.append(f"Focus next on: {', '.join(weaknesses)}.")
    parts.append(
        "Note: Self-assessment results measure practice readiness and are kept separate "
        "from professionally verified skills."
    )
    return " ".join(parts)
