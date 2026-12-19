"""Business logic for Phase 2 AI-Powered Skill Self-Assessments.

Enforces:
- Strict student ownership on every read, progress save, submit, and result fetch.
- Only confirmed skills from public.student_skills (max 5) are accepted.
- Zero leakage of correct_option / explanation before submission.
- 24-hour expiry on unfinished self-assessments; full resume across refresh & logout.
- Transactional atomic creation and submission via Supabase RPCs.
- Complete separation from CV-extracted, student-confirmed, and professionally verified skills.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import status

from app.core.errors import AppError
from app.db.supabase import SupabaseClient
from app.schemas.assessment import (
    ALLOWED_QUESTION_COUNTS,
    DEFAULT_QUESTION_COUNT,
    MAX_SELECTED_SKILLS,
    SELF_ASSESSMENT_EXPIRY_HOURS,
    AnswerItem,
    AssessmentHistoryResponse,
    AssessmentOptionPublic,
    AssessmentQuestionPublic,
    AssessmentResultResponse,
    AssessmentSessionResponse,
    AssessmentSummaryItem,
    CreateSelfAssessmentRequest,
    QuestionReviewItem,
    RecommendationItem,
    SkillPerformanceItem,
)
from app.services.assessment_scorer import score_assessment_deterministically
from app.services.gemini_mcq_service import generate_mcqs_with_gemini
from app.services.skill_normalizer import normalize_skill
from app.services.student_skills_service import get_student_skills_rows

logger = logging.getLogger(__name__)

# Pre-submission SELECT explicitly excludes correct_option & explanation!
_PUBLIC_QUESTION_COLUMNS = "id,order_index,skill_name,difficulty,question_text,options"
_GRADING_QUESTION_COLUMNS = (
    "id,order_index,skill_name,normalized_skill_key,difficulty,"
    "question_text,options,correct_option,explanation"
)
_ASSESSMENT_COLUMNS = (
    "id,title,assessment_type,selected_skills,question_count,difficulty,"
    "status,model_used,started_at,submitted_at,expires_at,created_at"
)
_RESULT_COLUMNS = (
    "id,assessment_id,overall_score,total_questions,correct_count,incorrect_count,"
    "skill_breakdown,strengths,weaknesses,recommendations,ai_feedback,"
    "evaluator_model,evidence_type,evaluated_at"
)


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _is_expired(row: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    if row.get("status") == "expired":
        return True
    if row.get("status") != "in_progress":
        return False
    exp = _parse_dt(row.get("expires_at"))
    ref = now or datetime.now(timezone.utc)
    return exp is not None and exp <= ref


async def _expire_if_overdue(
    db: SupabaseClient, row: Dict[str, Any], student_user_id: str
) -> Dict[str, Any]:
    if row.get("status") == "in_progress" and _is_expired(row):
        await db.update(
            "assessments",
            filters={
                "id": f"eq.{row['id']}",
                "student_user_id": f"eq.{student_user_id}",
                "status": "eq.in_progress",
            },
            payload={"status": "expired"},
        )
        updated = dict(row)
        updated["status"] = "expired"
        return updated
    return row


def _normalize_options_list(raw_options: Any) -> List[AssessmentOptionPublic]:
    opts: List[AssessmentOptionPublic] = []
    if isinstance(raw_options, list):
        for entry in raw_options:
            if isinstance(entry, dict) and entry.get("key") in ("A", "B", "C", "D"):
                opts.append(
                    AssessmentOptionPublic(
                        key=entry["key"],
                        text=str(entry.get("text") or ""),
                    )
                )
    return sorted(opts, key=lambda o: o.key)


def _serialize_summary(
    row: Dict[str, Any],
    *,
    result_row: Optional[Dict[str, Any]] = None,
    answered_count: int = 0,
) -> AssessmentSummaryItem:
    selected = row.get("selected_skills") or []
    q_count = int(row.get("question_count") or 0)
    return AssessmentSummaryItem(
        id=str(row["id"]),
        title=str(row.get("title") or "Skill Self-Assessment"),
        assessment_type="self_assessment",
        selected_skills=[str(s) for s in selected],
        question_count=q_count,
        difficulty=str(row.get("difficulty") or "Mixed"),
        status=str(row.get("status") or "in_progress"),  # type: ignore[arg-type]
        answered_count=answered_count,
        overall_score=(
            float(result_row["overall_score"])
            if result_row and result_row.get("overall_score") is not None
            else None
        ),
        correct_count=(
            int(result_row["correct_count"])
            if result_row and result_row.get("correct_count") is not None
            else None
        ),
        incorrect_count=(
            int(result_row["incorrect_count"])
            if result_row and result_row.get("incorrect_count") is not None
            else None
        ),
        started_at=_parse_dt(row.get("started_at")),
        submitted_at=_parse_dt(row.get("submitted_at")),
        expires_at=_parse_dt(row.get("expires_at")),
        created_at=_parse_dt(row.get("created_at")),
    )


def _validate_uuid(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError) as exc:
        raise AppError(
            message="Assessment not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="ASSESSMENT_NOT_FOUND",
        ) from exc


async def _get_owned_self_assessment(
    db: SupabaseClient, assessment_id: str, student_user_id: str
) -> Dict[str, Any]:
    safe_id = _validate_uuid(assessment_id)
    row = await db.select_one(
        "assessments",
        filters={
            "id": f"eq.{safe_id}",
            "student_user_id": f"eq.{student_user_id}",
            "assessment_type": "eq.self_assessment",
        },
        columns=_ASSESSMENT_COLUMNS,
    )
    if not row:
        raise AppError(
            message="Assessment not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="ASSESSMENT_NOT_FOUND",
        )
    return await _expire_if_overdue(db, row, student_user_id)


async def create_self_assessment(
    db: SupabaseClient,
    student_user_id: str,
    request: CreateSelfAssessmentRequest,
) -> AssessmentSessionResponse:
    """Validate confirmed skills, generate & validate MCQs via Gemini, persist atomically."""
    skill_rows = await get_student_skills_rows(db, student_user_id)
    confirmed_by_key: Dict[str, str] = {
        str(r["normalized_key"]): str(r["name"])
        for r in skill_rows
        if r.get("is_confirmed") and r.get("normalized_key") and r.get("name")
    }
    if not confirmed_by_key:
        raise AppError(
            message="Please review and confirm your skills in Profile & CV before starting a self-assessment.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="NO_CONFIRMED_SKILLS",
        )

    requested_skills: List[Tuple[str, str]] = []
    seen_keys = set()
    for raw_name in request.selected_skills:
        norm_key, _ = normalize_skill(raw_name)
        if not norm_key or norm_key in seen_keys:
            continue
        if norm_key not in confirmed_by_key:
            raise AppError(
                message=f"'{raw_name}' is not in your confirmed skills list. Only confirmed skills can be assessed.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SKILL_NOT_CONFIRMED",
            )
        seen_keys.add(norm_key)
        requested_skills.append((norm_key, confirmed_by_key[norm_key]))

    if not requested_skills:
        raise AppError(
            message="Please select at least 1 confirmed skill.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="NO_SKILLS_SELECTED",
        )
    if len(requested_skills) > MAX_SELECTED_SKILLS:
        raise AppError(
            message=f"You can select at most {MAX_SELECTED_SKILLS} skills per assessment.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TOO_MANY_SKILLS",
        )

    # Generate, strictly validate, and shuffle options before touching DB
    prepared_questions, model_used = await asyncio.to_thread(
        generate_mcqs_with_gemini,
        requested_skills=requested_skills,
        question_count=request.question_count,
        difficulty=request.difficulty,
    )

    display_names = [name for _k, name in requested_skills]
    title = f"Self-Assessment: {', '.join(display_names[:3])}" + (
        f" +{len(display_names) - 3} more" if len(display_names) > 3 else ""
    )
    expires_at = datetime.now(timezone.utc) + timedelta(hours=SELF_ASSESSMENT_EXPIRY_HOURS)

    assessment_id = await db.rpc(
        "create_self_assessment_with_questions",
        {
            "p_student_user_id": student_user_id,
            "p_title": title[:160],
            "p_skill_domain": ", ".join(display_names)[:200],
            "p_selected_skills": display_names,
            "p_question_count": request.question_count,
            "p_difficulty": request.difficulty,
            "p_model_used": model_used,
            "p_expires_at": expires_at.isoformat(),
            "p_questions": prepared_questions,
        },
    )
    if not assessment_id:
        raise AppError(
            message="Could not save the generated assessment. Please try again.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="ASSESSMENT_CREATE_FAILED",
        )

    return await get_self_assessment_session(db, str(assessment_id), student_user_id)


async def list_self_assessments(
    db: SupabaseClient, student_user_id: str
) -> AssessmentHistoryResponse:
    """List the student's self-assessment history (newest first)."""
    rows = await db.select_many(
        "assessments",
        filters={
            "student_user_id": f"eq.{student_user_id}",
            "assessment_type": "eq.self_assessment",
        },
        columns=_ASSESSMENT_COLUMNS,
        order="created_at.desc",
    )

    if not rows:
        return AssessmentHistoryResponse(assessments=[], total=0)

    # Auto-expire any overdue in_progress assessments
    checked_rows: List[Dict[str, Any]] = []
    for row in rows:
        checked_rows.append(await _expire_if_overdue(db, row, student_user_id))

    result_rows = await db.select_many(
        "assessment_results",
        filters={
            "student_user_id": f"eq.{student_user_id}",
            "evidence_type": "eq.self_assessment",
        },
        columns="assessment_id,overall_score,total_questions,correct_count,incorrect_count",
    )
    results_by_aid = {str(r["assessment_id"]): r for r in result_rows}

    # Count saved draft answers for in_progress items so UI shows resume progress
    in_progress_ids = [
        str(r["id"]) for r in checked_rows if r.get("status") == "in_progress"
    ]
    answered_counts: Dict[str, int] = {}
    if in_progress_ids:
        resp_rows = await db.select_many(
            "assessment_responses",
            filters={
                "student_user_id": f"eq.{student_user_id}",
                "assessment_id": f"in.({','.join(in_progress_ids)})",
            },
            columns="assessment_id",
        )
        for rr in resp_rows:
            aid = str(rr["assessment_id"])
            answered_counts[aid] = answered_counts.get(aid, 0) + 1

    summaries = [
        _serialize_summary(
            row,
            result_row=results_by_aid.get(str(row["id"])),
            answered_count=answered_counts.get(str(row["id"]), 0),
        )
        for row in checked_rows
    ]
    return AssessmentHistoryResponse(
        assessments=summaries,
        total=len(summaries),
        allowed_question_counts=list(ALLOWED_QUESTION_COUNTS),
        default_question_count=DEFAULT_QUESTION_COUNT,
        max_selected_skills=MAX_SELECTED_SKILLS,
    )


async def get_self_assessment_session(
    db: SupabaseClient, assessment_id: str, student_user_id: str
) -> AssessmentSessionResponse:
    """Fetch a sanitized self-assessment session (NEVER includes answer keys)."""
    row = await _get_owned_self_assessment(db, assessment_id, student_user_id)

    question_rows = await db.select_many(
        "assessment_questions",
        filters={"assessment_id": f"eq.{assessment_id}"},
        columns=_PUBLIC_QUESTION_COLUMNS,
        order="order_index.asc",
    )
    questions = [
        AssessmentQuestionPublic(
            id=str(q["id"]),
            order_index=int(q["order_index"]),
            skill_name=str(q["skill_name"]),
            difficulty=str(q["difficulty"]),  # type: ignore[arg-type]
            question_text=str(q["question_text"]),
            options=_normalize_options_list(q.get("options")),
        )
        for q in question_rows
    ]

    # Return ONLY selected_option drafts (never is_correct!)
    saved_rows = await db.select_many(
        "assessment_responses",
        filters={
            "assessment_id": f"eq.{assessment_id}",
            "student_user_id": f"eq.{student_user_id}",
        },
        columns="question_id,selected_option",
    )
    saved_answers = {
        str(r["question_id"]): str(r["selected_option"])  # type: ignore[misc]
        for r in saved_rows
        if r.get("selected_option") in ("A", "B", "C", "D")
    }

    result_row = None
    if row.get("status") in ("submitted", "evaluated"):
        result_row = await db.select_one(
            "assessment_results",
            filters={
                "assessment_id": f"eq.{assessment_id}",
                "student_user_id": f"eq.{student_user_id}",
            },
            columns="overall_score,correct_count,incorrect_count",
        )

    summary = _serialize_summary(
        row, result_row=result_row, answered_count=len(saved_answers)
    )
    return AssessmentSessionResponse(
        assessment=summary,
        questions=questions,
        saved_answers=saved_answers,  # type: ignore[arg-type]
    )


async def save_self_assessment_progress(
    db: SupabaseClient,
    assessment_id: str,
    student_user_id: str,
    answers: List[AnswerItem],
) -> Dict[str, Any]:
    """Persist in-progress draft answers so work survives refresh and logout/login."""
    row = await _get_owned_self_assessment(db, assessment_id, student_user_id)
    if row.get("status") == "expired":
        raise AppError(
            message="This assessment has expired (24-hour limit).",
            status_code=status.HTTP_410_GONE,
            code="ASSESSMENT_EXPIRED",
        )
    if row.get("status") != "in_progress":
        raise AppError(
            message="Answers cannot be modified after submission.",
            status_code=status.HTTP_409_CONFLICT,
            code="ASSESSMENT_ALREADY_SUBMITTED",
        )

    q_rows = await db.select_many(
        "assessment_questions",
        filters={"assessment_id": f"eq.{assessment_id}"},
        columns="id",
    )
    valid_qids = {str(q["id"]) for q in q_rows}

    deduped: Dict[str, str] = {}
    for item in answers:
        if item.question_id not in valid_qids:
            raise AppError(
                message="Invalid question ID for this assessment.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_QUESTION_ID",
            )
        deduped[item.question_id] = item.selected_option

    rpc_answers = [
        {"question_id": qid, "selected_option": opt}
        for qid, opt in deduped.items()
    ]
    try:
        saved_count = await db.rpc(
            "save_self_assessment_progress",
            {
                "p_assessment_id": assessment_id,
                "p_student_user_id": student_user_id,
                "p_answers": rpc_answers,
            },
        )
    except AppError as exc:
        latest = await db.select_one(
            "assessments",
            filters={
                "id": f"eq.{assessment_id}",
                "student_user_id": f"eq.{student_user_id}",
            },
            columns="status,expires_at",
        )
        if latest and latest.get("status") in ("submitted", "evaluated"):
            raise AppError(
                message="Answers cannot be modified after submission.",
                status_code=status.HTTP_409_CONFLICT,
                code="ASSESSMENT_ALREADY_SUBMITTED",
            ) from exc
        if latest and _is_expired(latest):
            await _expire_if_overdue(db, {"id": assessment_id, **latest}, student_user_id)
            raise AppError(
                message="This assessment has expired (24-hour limit).",
                status_code=status.HTTP_410_GONE,
                code="ASSESSMENT_EXPIRED",
            ) from exc
        raise

    return {"saved_count": int(saved_count or len(deduped)), "status": "in_progress"}


async def submit_self_assessment(
    db: SupabaseClient,
    assessment_id: str,
    student_user_id: str,
    answers: List[AnswerItem],
) -> AssessmentResultResponse:
    """Validate completeness, grade deterministically, and commit atomically via RPC."""
    row = await _get_owned_self_assessment(db, assessment_id, student_user_id)
    if row.get("status") == "expired":
        raise AppError(
            message="This assessment has expired (24-hour limit) and can no longer be submitted.",
            status_code=status.HTTP_410_GONE,
            code="ASSESSMENT_EXPIRED",
        )
    if row.get("status") in ("submitted", "evaluated"):
        raise AppError(
            message="This assessment has already been submitted.",
            status_code=status.HTTP_409_CONFLICT,
            code="ASSESSMENT_ALREADY_SUBMITTED",
        )
    if row.get("status") != "in_progress":
        raise AppError(
            message="This assessment is not open for submission.",
            status_code=status.HTTP_409_CONFLICT,
            code="INVALID_ASSESSMENT_STATE",
        )

    # Fetch full question rows on backend ONLY for validation + deterministic breakdown
    question_rows = await db.select_many(
        "assessment_questions",
        filters={"assessment_id": f"eq.{assessment_id}"},
        columns=_GRADING_QUESTION_COLUMNS,
        order="order_index.asc",
    )
    if not question_rows:
        raise AppError(
            message="No questions found for this assessment.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="NO_QUESTIONS_FOUND",
        )

    valid_qids = {str(q["id"]) for q in question_rows}
    answer_map: Dict[str, str] = {}
    for item in answers:
        if item.question_id not in valid_qids:
            raise AppError(
                message="Submitted answers contain an invalid question ID.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_QUESTION_ID",
            )
        if item.question_id in answer_map:
            raise AppError(
                message="Duplicate answers submitted for the same question.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="DUPLICATE_ANSWER",
            )
        answer_map[item.question_id] = item.selected_option

    if set(answer_map.keys()) != valid_qids:
        missing = len(valid_qids) - len(answer_map)
        raise AppError(
            message=f"Please answer all questions before submitting ({missing} remaining).",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INCOMPLETE_ANSWERS",
        )

    scored = score_assessment_deterministically(question_rows, answer_map)

    rpc_payload = {
        "p_assessment_id": assessment_id,
        "p_student_user_id": student_user_id,
        "p_answers": [
            {"question_id": qid, "selected_option": opt}
            for qid, opt in answer_map.items()
        ],
        "p_strengths": scored["strengths"],
        "p_weaknesses": scored["weaknesses"],
        "p_recommendations": scored["recommendations"],
        "p_skill_breakdown": scored["skill_breakdown_map"],
        "p_ai_feedback": scored["ai_feedback"],
    }

    try:
        await db.rpc("submit_self_assessment", rpc_payload)
    except AppError as exc:
        # Map concurrency/state errors cleanly even if a race slipped past the pre-check
        latest = await db.select_one(
            "assessments",
            filters={
                "id": f"eq.{assessment_id}",
                "student_user_id": f"eq.{student_user_id}",
            },
            columns="status,expires_at",
        )
        if latest and latest.get("status") in ("submitted", "evaluated"):
            raise AppError(
                message="This assessment has already been submitted.",
                status_code=status.HTTP_409_CONFLICT,
                code="ASSESSMENT_ALREADY_SUBMITTED",
            ) from exc
        if latest and _is_expired(latest):
            await _expire_if_overdue(db, {"id": assessment_id, **latest}, student_user_id)
            raise AppError(
                message="This assessment has expired (24-hour limit).",
                status_code=status.HTTP_410_GONE,
                code="ASSESSMENT_EXPIRED",
            ) from exc
        raise

    return await get_self_assessment_result(db, assessment_id, student_user_id)


async def get_self_assessment_result(
    db: SupabaseClient, assessment_id: str, student_user_id: str
) -> AssessmentResultResponse:
    """Return full report and question-by-question review ONLY after submission."""
    row = await _get_owned_self_assessment(db, assessment_id, student_user_id)
    if row.get("status") not in ("submitted", "evaluated"):
        raise AppError(
            message="Assessment results are only available after submission.",
            status_code=status.HTTP_409_CONFLICT,
            code="ASSESSMENT_NOT_SUBMITTED",
        )

    result_row = await db.select_one(
        "assessment_results",
        filters={
            "assessment_id": f"eq.{assessment_id}",
            "student_user_id": f"eq.{student_user_id}",
        },
        columns=_RESULT_COLUMNS,
    )
    if not result_row:
        raise AppError(
            message="Assessment result not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="RESULT_NOT_FOUND",
        )

    question_rows = await db.select_many(
        "assessment_questions",
        filters={"assessment_id": f"eq.{assessment_id}"},
        columns=_GRADING_QUESTION_COLUMNS,
        order="order_index.asc",
    )
    response_rows = await db.select_many(
        "assessment_responses",
        filters={
            "assessment_id": f"eq.{assessment_id}",
            "student_user_id": f"eq.{student_user_id}",
        },
        columns="question_id,selected_option,is_correct",
    )
    resp_by_qid = {str(r["question_id"]): r for r in response_rows}

    review_items: List[QuestionReviewItem] = []
    for q in question_rows:
        qid = str(q["id"])
        ans = resp_by_qid.get(qid)
        if not ans or ans.get("selected_option") not in ("A", "B", "C", "D"):
            raise AppError(
                message="Assessment response data is incomplete.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="RESULT_INCOMPLETE",
            )
        selected = str(ans["selected_option"])
        correct = str(q["correct_option"])
        review_items.append(
            QuestionReviewItem(
                id=qid,
                order_index=int(q["order_index"]),
                skill_name=str(q["skill_name"]),
                difficulty=str(q["difficulty"]),  # type: ignore[arg-type]
                question_text=str(q["question_text"]),
                options=_normalize_options_list(q.get("options")),
                selected_option=selected,  # type: ignore[arg-type]
                correct_option=correct,  # type: ignore[arg-type]
                is_correct=bool(ans.get("is_correct", selected == correct)),
                explanation=str(q.get("explanation") or ""),
            )
        )

    # Convert stored skill_breakdown map to sorted list
    raw_breakdown = result_row.get("skill_breakdown") or {}
    skill_items: List[SkillPerformanceItem] = []
    if isinstance(raw_breakdown, dict):
        for s_name, metrics in raw_breakdown.items():
            if not isinstance(metrics, dict):
                continue
            skill_items.append(
                SkillPerformanceItem(
                    skill_name=str(s_name),
                    normalized_key=str(metrics.get("normalized_key") or s_name.lower()),
                    total=int(metrics.get("total") or 0),
                    correct=int(metrics.get("correct") or 0),
                    incorrect=int(metrics.get("incorrect") or 0),
                    percentage=float(metrics.get("percentage") or 0.0),
                    level=str(metrics.get("level") or "developing"),  # type: ignore[arg-type]
                )
            )
    skill_items.sort(key=lambda x: (-x.percentage, x.skill_name.lower()))

    raw_recs = result_row.get("recommendations") or []
    recommendations = [
        RecommendationItem.model_validate(r)
        for r in raw_recs
        if isinstance(r, dict)
    ]

    summary = _serialize_summary(
        row, result_row=result_row, answered_count=len(review_items)
    )
    return AssessmentResultResponse(
        assessment=summary,
        evidence_type="self_assessment",
        overall_score=float(result_row.get("overall_score") or 0.0),
        total_questions=int(result_row.get("total_questions") or len(review_items)),
        correct_count=int(result_row.get("correct_count") or 0),
        incorrect_count=int(result_row.get("incorrect_count") or 0),
        skill_breakdown=skill_items,
        strengths=[str(s) for s in (result_row.get("strengths") or [])],
        weaknesses=[str(w) for w in (result_row.get("weaknesses") or [])],
        recommendations=recommendations,
        questions=review_items,
        evaluator_model=str(result_row.get("evaluator_model") or "deterministic-mcq-scorer-v1"),
        evaluated_at=_parse_dt(result_row.get("evaluated_at")),
    )
