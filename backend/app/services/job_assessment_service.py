"""Business logic for Phase 3 HR Job-Based AI Assessments & Applicant Evaluation.

Uses the five hardened Phase 3 PostgreSQL RPCs exclusively for state transitions:
- replace_job_template_questions
- apply_for_job
- start_job_assessment
- save_job_assessment_progress
- submit_job_assessment

Security invariants enforced here:
- Every HR route verifies job/template ownership against verified Firebase `hr_user_id`.
- Every Student route derives `student_user_id` strictly from verified Firebase token.
- Students NEVER receive `correct_option`, `explanation`, or question-level reviews
  before OR after submission for job-assigned assessments.
- Advisory integrity events never affect marks, score, band, or recruitment status.
- Assessment completion never overwrites later HR recruitment decisions.
- Existing open jobs with `assessment_required=True` and no approved template block
  new applications cleanly with HTTP 409 `ASSESSMENT_NOT_READY`.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from fastapi import status

from app.core.errors import AppError
from app.db.supabase import SupabaseClient
from app.schemas.assessment import AnswerItem, AssessmentOptionPublic, DifficultyLevel
from app.schemas.job_assessment import (
    JOB_ASSESSMENT_DURATION_MINS,
    JOB_ASSESSMENT_QUESTION_COUNT,
    JOB_ASSESSMENT_TOTAL_MARKS,
    ApplicantSortBy,
    ApplyForJobResponse,
    AssessmentState,
    HRApplicantCompareResponse,
    HRApplicantDetailResponse,
    HRApplicantJobOption,
    HRApplicantsListResponse,
    HRApplicantSummaryItem,
    HRIntegrityEventItem,
    HRQuestionReviewItem,
    HRRecruitmentStatus,
    IntegrityEventRequest,
    JobAssessmentInstructionsResponse,
    JobAssessmentQuestionPublic,
    JobAssessmentSessionResponse,
    JobAssessmentStudentResultResponse,
    JobTemplateResponse,
    ReplaceSingleQuestionAIRequest,
    StudentApplicationItem,
    StudentApplicationsListResponse,
    TemplateOptionItem,
    TemplateQuestionInput,
    TemplateQuestionResponse,
)
from app.services.gemini_job_mcq_service import (
    generate_job_assessment_mcqs,
    generate_single_replacement_mcq,
    normalize_unicode_stem,
)
from app.services.skill_normalizer import normalize_skill
from app.services.storage_service import SupabaseStorageService, assert_owner_path

logger = logging.getLogger(__name__)

_JOB_FIELDS = (
    "id,hr_user_id,title,description,required_skills,experience_level,"
    "assessment_required,assessment_duration_mins,status"
)
_TEMPLATE_FIELDS = (
    "id,job_id,hr_user_id,status,question_count,duration_mins,total_marks,"
    "pass_threshold,borderline_threshold,model_used,approved_at,approved_by,"
    "created_at,updated_at"
)
_TEMPLATE_Q_FIELDS = (
    "id,template_id,order_index,skill_name,normalized_skill_key,difficulty,"
    "question_text,options,correct_option,explanation,source"
)
# Student-facing question columns explicitly exclude correct_option & explanation!
_STUDENT_Q_FIELDS = "id,order_index,skill_name,difficulty,question_text,options"
_HR_Q_FIELDS = (
    "id,order_index,skill_name,difficulty,question_text,options,"
    "correct_option,explanation"
)
_ASSESSMENT_FIELDS = (
    "id,job_id,template_id,student_user_id,assessment_type,status,"
    "question_count,started_at,submitted_at,expires_at,auto_submitted,created_at"
)
_RESULT_FIELDS = (
    "id,assessment_id,student_user_id,overall_score,marks_obtained,total_marks,"
    "result_band,skill_breakdown,strengths,weaknesses,recommendations,"
    "ai_feedback,evidence_type,evaluated_at"
)

_RPC_ERROR_MAP: Dict[str, Tuple[int, str, str]] = {
    "JOB_NOT_FOUND": (status.HTTP_404_NOT_FOUND, "JOB_NOT_FOUND", "Job posting not found."),
    "JOB_NOT_OPEN": (status.HTTP_409_CONFLICT, "JOB_NOT_OPEN", "This job is not currently accepting applications."),
    "ASSESSMENT_NOT_READY": (
        status.HTTP_409_CONFLICT,
        "ASSESSMENT_NOT_READY",
        "This job's required assessment is not yet approved and ready for applications.",
    ),
    "ALREADY_APPLIED": (
        status.HTTP_409_CONFLICT,
        "ALREADY_APPLIED",
        "You have already applied for this job.",
    ),
    "INVALID_CV_PATH": (
        status.HTTP_400_BAD_REQUEST,
        "INVALID_CV_PATH",
        "Attached CV path is invalid or does not belong to your account.",
    ),
    "APPLICANT_NOT_FOUND": (
        status.HTTP_404_NOT_FOUND,
        "APPLICANT_NOT_FOUND",
        "You must apply for this job before accessing its assessment.",
    ),
    "APPLICANT_INELIGIBLE": (
        status.HTTP_403_FORBIDDEN,
        "APPLICANT_INELIGIBLE",
        "Your application is no longer eligible to start or resume this assessment.",
    ),
    "ASSESSMENT_NOT_REQUIRED": (
        status.HTTP_400_BAD_REQUEST,
        "ASSESSMENT_NOT_REQUIRED",
        "This job does not require an assessment.",
    ),
    "ASSESSMENT_ALREADY_COMPLETED": (
        status.HTTP_409_CONFLICT,
        "ASSESSMENT_ALREADY_COMPLETED",
        "You have already completed this job assessment. Reattempts are not allowed.",
    ),
    "ASSESSMENT_EXPIRED": (
        status.HTTP_410_GONE,
        "ASSESSMENT_EXPIRED",
        "Your 15-minute assessment window has ended. New answers can no longer be accepted.",
    ),
    "ASSESSMENT_NOT_FOUND": (
        status.HTTP_404_NOT_FOUND,
        "ASSESSMENT_NOT_FOUND",
        "Assessment attempt not found.",
    ),
    "ASSESSMENT_NOT_IN_PROGRESS": (
        status.HTTP_409_CONFLICT,
        "ASSESSMENT_NOT_IN_PROGRESS",
        "This assessment is no longer active.",
    ),
    "INVALID_UUID": (
        status.HTTP_400_BAD_REQUEST,
        "INVALID_UUID",
        "One or more identifiers in the request are malformed.",
    ),
    "DUPLICATE_ANSWER": (
        status.HTTP_400_BAD_REQUEST,
        "DUPLICATE_ANSWER",
        "Duplicate answers were submitted for the same question.",
    ),
    "INVALID_QUESTION_ID": (
        status.HTTP_400_BAD_REQUEST,
        "INVALID_QUESTION_ID",
        "Submitted answers contain a question that does not belong to this assessment.",
    ),
    "INVALID_ANSWERS_PAYLOAD": (
        status.HTTP_400_BAD_REQUEST,
        "INVALID_ANSWERS_PAYLOAD",
        "Submitted answers payload is invalid.",
    ),
    "INVALID_OPTION": (
        status.HTTP_400_BAD_REQUEST,
        "INVALID_OPTION",
        "Selected option must be A, B, C, or D.",
    ),
    "TEMPLATE_NOT_FOUND": (
        status.HTTP_404_NOT_FOUND,
        "TEMPLATE_NOT_FOUND",
        "Assessment template not found for this job.",
    ),
    "TEMPLATE_LOCKED": (
        status.HTTP_409_CONFLICT,
        "TEMPLATE_LOCKED",
        "This assessment template is locked because at least one candidate has already started it.",
    ),
    "TEMPLATE_APPROVED_REQUIRES_DRAFT": (
        status.HTTP_409_CONFLICT,
        "TEMPLATE_APPROVED_REQUIRES_DRAFT",
        "Approved templates must be moved back to draft before editing or deleting.",
    ),
    "TEMPLATE_REQUIRES_30_VALID_QUESTIONS": (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "TEMPLATE_REQUIRES_30_VALID_QUESTIONS",
        "An assessment must contain exactly 30 valid MCQs before approval.",
    ),
    "TEMPLATE_APPROVAL_METADATA_REQUIRED": (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "TEMPLATE_APPROVAL_METADATA_REQUIRED",
        "Approval metadata is required to approve this template.",
    ),
    "DUPLICATE_TEMPLATE_QUESTION": (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "DUPLICATE_TEMPLATE_QUESTION",
        "Duplicate questions were detected. Every question must be unique.",
    ),
    "INVALID_QUESTION_COUNT": (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "INVALID_QUESTION_COUNT",
        "Assessment templates must contain between 1 and 30 questions.",
    ),
    "INVALID_MCQ_OPTIONS": (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "INVALID_MCQ_OPTIONS",
        "Each question must have 4 distinct non-empty options labeled A, B, C, and D.",
    ),
    "INVALID_CORRECT_OPTION": (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "INVALID_CORRECT_OPTION",
        "Correct option must be one of A, B, C, or D.",
    ),
    "HR_OWNERSHIP_REQUIRED": (
        status.HTTP_403_FORBIDDEN,
        "JOB_OWNERSHIP_REQUIRED",
        "You do not have permission to modify another recruiter's assessment template.",
    ),
}

_ELIGIBLE_TO_START = frozenset({"applied", "assessment_invited"})
_COMPLETION_MESSAGE = (
    "Your assessment has been submitted and recorded. "
    "The hiring team will review your results alongside your application."
)

# Phase 4 canonical 11 recruitment statuses: labels, student-safe descriptions,
# timeline stage indices, and terminal flags.
_LEGACY_STATUS_MAP: Dict[str, HRRecruitmentStatus] = {
    "assessment_invited": "applied",
    "assessment_completed": "applied",
    "interview_invited": "interview_scheduled",
    "screening": "under_review",
}

_STATUS_METADATA: Dict[HRRecruitmentStatus, Dict[str, Any]] = {
    "applied": {
        "label": "Applied",
        "description": "Your application has been received.",
        "stage": 0,
        "terminal": False,
    },
    "under_review": {
        "label": "Under Review",
        "description": "HR is reviewing your application.",
        "stage": 1,
        "terminal": False,
    },
    "review_completed": {
        "label": "Review Completed",
        "description": "The hiring team has completed the initial review of your application.",
        "stage": 2,
        "terminal": False,
    },
    "shortlisted": {
        "label": "Shortlisted",
        "description": "You have been selected for the next recruitment stage.",
        "stage": 3,
        "terminal": False,
    },
    "interview_scheduled": {
        "label": "Interview Scheduled",
        "description": "Your interview has been arranged.",
        "stage": 4,
        "terminal": False,
    },
    "interview_completed": {
        "label": "Interview Completed",
        "description": "Your interview has been completed and is awaiting final evaluation.",
        "stage": 5,
        "terminal": False,
    },
    "offer_extended": {
        "label": "Offer Extended",
        "description": "The company has extended an employment offer.",
        "stage": 6,
        "terminal": False,
    },
    "hired": {
        "label": "Hired",
        "description": "Congratulations! You have been selected for this position.",
        "stage": 7,
        "terminal": True,
    },
    "rejected": {
        "label": "Rejected",
        "description": "Thank you for applying. The hiring team has decided not to move forward.",
        "stage": -1,
        "terminal": True,
    },
    "withdrawn": {
        "label": "Withdrawn",
        "description": "This application has been withdrawn from the hiring process.",
        "stage": -1,
        "terminal": True,
    },
    "application_closed": {
        "label": "Application Closed",
        "description": "This application is now closed for this position.",
        "stage": -1,
        "terminal": True,
    },
}


def normalize_recruitment_status(raw: Optional[str]) -> HRRecruitmentStatus:
    """Map legacy DB enum values cleanly onto the 11 canonical Phase 4 statuses."""
    val = str(raw or "applied").strip().lower()
    if val in _STATUS_METADATA:
        return val  # type: ignore[return-value]
    return _LEGACY_STATUS_MAP.get(val, "applied")


def _derive_assessment_state(
    assessment_required: bool, assessment_row: Optional[Dict[str, Any]]
) -> Tuple[Optional[AssessmentState], bool]:
    """Return independent (assessment_status, assessment_in_progress).

    Assessment status is strictly binary when required: 'pending' or 'completed'.
    It never alters recruitment/application status.
    """
    if not assessment_required:
        return None, False
    if assessment_row and assessment_row.get("status") in ("submitted", "evaluated"):
        return "completed", False
    in_progress = bool(assessment_row and assessment_row.get("status") == "in_progress")
    return "pending", in_progress


def _validate_uuid(raw: str, label: str = "id") -> str:
    try:
        return str(UUID(str(raw)))
    except (ValueError, TypeError) as exc:
        raise AppError(
            message=f"Invalid {label} identifier.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_UUID",
        ) from exc


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _raise_mapped_rpc_error(exc: AppError) -> None:
    code = getattr(exc, "rpc_code", None)
    if code and code in _RPC_ERROR_MAP:
        http_status, api_code, msg = _RPC_ERROR_MAP[code]
        raise AppError(message=msg, status_code=http_status, code=api_code) from exc
    raise exc


def _is_overdue(assessment_row: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    if assessment_row.get("status") != "in_progress":
        return False
    exp = _parse_dt(assessment_row.get("expires_at"))
    ref = now or datetime.now(timezone.utc)
    return exp is not None and exp <= ref


def _parse_options_template(raw: Any) -> List[TemplateOptionItem]:
    items: List[TemplateOptionItem] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict) and entry.get("key") in ("A", "B", "C", "D"):
                items.append(
                    TemplateOptionItem(key=entry["key"], text=str(entry.get("text") or ""))
                )
    return sorted(items, key=lambda o: o.key)


def _parse_options_public(raw: Any) -> List[AssessmentOptionPublic]:
    items: List[AssessmentOptionPublic] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict) and entry.get("key") in ("A", "B", "C", "D"):
                items.append(
                    AssessmentOptionPublic(key=entry["key"], text=str(entry.get("text") or ""))
                )
    return sorted(items, key=lambda o: o.key)


def _validate_template_questions(questions: List[Dict[str, Any]]) -> List[str]:
    errors: List[str] = []
    if len(questions) != JOB_ASSESSMENT_QUESTION_COUNT:
        errors.append(
            f"Template has {len(questions)} question(s); exactly {JOB_ASSESSMENT_QUESTION_COUNT} are required for approval."
        )
    seen_stems: set[str] = set()
    for idx, q in enumerate(questions, start=1):
        text = str(q.get("question_text") or "").strip()
        if len(text) < 10:
            errors.append(f"Question {idx}: text must be at least 10 characters.")
        stem = normalize_unicode_stem(text)
        if stem and stem in seen_stems:
            errors.append(f"Question {idx}: duplicate question statement detected.")
        elif stem:
            seen_stems.add(stem)

        opts = q.get("options") or []
        if not isinstance(opts, list) or len(opts) != 4:
            errors.append(f"Question {idx}: must have exactly 4 options (A, B, C, D).")
        else:
            keys = {str(o.get("key") or "").upper() for o in opts if isinstance(o, dict)}
            texts = {
                " ".join(str(o.get("text") or "").lower().split())
                for o in opts
                if isinstance(o, dict) and str(o.get("text") or "").strip()
            }
            if keys != {"A", "B", "C", "D"} or len(texts) != 4:
                errors.append(f"Question {idx}: options must be 4 distinct non-empty values labeled A–D.")

        if str(q.get("correct_option") or "").upper() not in ("A", "B", "C", "D"):
            errors.append(f"Question {idx}: valid correct option (A–D) required.")
    return errors


async def _get_owned_job(db: SupabaseClient, job_id: str, hr_user_id: str) -> Dict[str, Any]:
    safe_job_id = _validate_uuid(job_id, "job")
    job = await db.select_one("jobs", filters={"id": f"eq.{safe_job_id}"}, columns=_JOB_FIELDS)
    if not job:
        raise AppError("Job posting not found.", status.HTTP_404_NOT_FOUND, "JOB_NOT_FOUND")
    if str(job.get("hr_user_id")) != hr_user_id:
        raise AppError(
            "You do not have permission to access another recruiter's job.",
            status.HTTP_403_FORBIDDEN,
            "JOB_OWNERSHIP_REQUIRED",
        )
    return job


async def _get_or_create_template_row(
    db: SupabaseClient, job: Dict[str, Any], hr_user_id: str
) -> Dict[str, Any]:
    row = await db.select_one(
        "job_assessment_templates",
        filters={"job_id": f"eq.{job['id']}"},
        columns=_TEMPLATE_FIELDS,
    )
    if row:
        return row
    created = await db.insert_one(
        "job_assessment_templates",
        {
            "job_id": job["id"],
            "hr_user_id": hr_user_id,
            "status": "draft",
            "question_count": JOB_ASSESSMENT_QUESTION_COUNT,
            "duration_mins": JOB_ASSESSMENT_DURATION_MINS,
            "total_marks": JOB_ASSESSMENT_TOTAL_MARKS,
            "pass_threshold": 70.0,
            "borderline_threshold": 50.0,
        },
    )
    return created


def _serialize_template(
    tpl: Dict[str, Any],
    job: Dict[str, Any],
    questions: List[Dict[str, Any]],
) -> JobTemplateResponse:
    validation_errors = _validate_template_questions(questions)
    tpl_status = str(tpl.get("status") or "draft")
    q_models = [
        TemplateQuestionResponse(
            id=str(q["id"]),
            order_index=int(q.get("order_index") or 0),
            skill_name=str(q.get("skill_name") or ""),
            normalized_skill_key=str(q.get("normalized_skill_key") or ""),
            difficulty=str(q.get("difficulty") or "Intermediate"),  # type: ignore[arg-type]
            question_text=str(q.get("question_text") or ""),
            options=_parse_options_template(q.get("options")),
            correct_option=str(q.get("correct_option") or "A"),  # type: ignore[arg-type]
            explanation=str(q.get("explanation") or ""),
            source=str(q.get("source") or "ai_generated"),  # type: ignore[arg-type]
        )
        for q in sorted(questions, key=lambda r: int(r.get("order_index") or 0))
    ]
    return JobTemplateResponse(
        id=str(tpl["id"]),
        job_id=str(job["id"]),
        job_title=str(job.get("title") or ""),
        required_skills=list(job.get("required_skills") or []),
        experience_level=job.get("experience_level"),
        status=tpl_status,  # type: ignore[arg-type]
        question_count=int(tpl.get("question_count") or JOB_ASSESSMENT_QUESTION_COUNT),
        duration_mins=int(tpl.get("duration_mins") or JOB_ASSESSMENT_DURATION_MINS),
        total_marks=int(tpl.get("total_marks") or JOB_ASSESSMENT_TOTAL_MARKS),
        pass_threshold=float(tpl.get("pass_threshold") or 70.0),
        borderline_threshold=float(tpl.get("borderline_threshold") or 50.0),
        model_used=tpl.get("model_used"),
        approved_at=_parse_dt(tpl.get("approved_at")),
        approved_by=tpl.get("approved_by"),
        questions=q_models,
        validation_errors=validation_errors,
        can_approve=(tpl_status == "draft" and len(validation_errors) == 0),
        is_editable=(tpl_status != "locked"),
        created_at=_parse_dt(tpl.get("created_at")),
        updated_at=_parse_dt(tpl.get("updated_at")),
    )


async def _lazy_auto_finalize_if_overdue(
    db: SupabaseClient, assessment_row: Dict[str, Any]
) -> Dict[str, Any]:
    """Server-authoritative lazy finalization for overdue job assessments."""
    if not _is_overdue(assessment_row):
        return assessment_row
    try:
        await db.rpc(
            "submit_job_assessment",
            {
                "p_assessment_id": str(assessment_row["id"]),
                "p_student_user_id": str(assessment_row["student_user_id"]),
                "p_answers": [],
            },
        )
        refreshed = await db.select_one(
            "assessments",
            filters={"id": f"eq.{assessment_row['id']}"},
            columns=_ASSESSMENT_FIELDS,
        )
        return refreshed or assessment_row
    except AppError as exc:
        logger.warning(
            "Lazy auto-finalize skipped/failed for assessment=%s: %s",
            assessment_row.get("id"),
            getattr(exc, "rpc_code", exc.code),
        )
        refreshed = await db.select_one(
            "assessments",
            filters={"id": f"eq.{assessment_row['id']}"},
            columns=_ASSESSMENT_FIELDS,
        )
        return refreshed or assessment_row


# ---------------------------------------------------------------------------
# HR Template Endpoints Business Logic
# ---------------------------------------------------------------------------


async def get_hr_job_template(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobTemplateResponse:
    job = await _get_owned_job(db, job_id, hr_user_id)
    tpl = await _get_or_create_template_row(db, job, hr_user_id)
    questions = await db.select_many(
        "job_assessment_template_questions",
        filters={"template_id": f"eq.{tpl['id']}"},
        columns=_TEMPLATE_Q_FIELDS,
        order="order_index.asc",
    )
    return _serialize_template(tpl, job, questions)


async def generate_hr_job_template(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobTemplateResponse:
    job = await _get_owned_job(db, job_id, hr_user_id)
    tpl = await _get_or_create_template_row(db, job, hr_user_id)
    if tpl.get("status") == "locked":
        raise AppError(
            "This template is locked because a candidate has already started the assessment.",
            status.HTTP_409_CONFLICT,
            "TEMPLATE_LOCKED",
        )

    prepared, model_used = await asyncio.to_thread(
        generate_job_assessment_mcqs,
        job_title=str(job.get("title") or ""),
        job_description=str(job.get("description") or ""),
        required_skills=list(job.get("required_skills") or []),
        experience_level=job.get("experience_level"),
    )

    try:
        await db.rpc(
            "replace_job_template_questions",
            {
                "p_template_id": str(tpl["id"]),
                "p_hr_user_id": hr_user_id,
                "p_model_used": model_used,
                "p_questions": prepared,
            },
        )
    except AppError as exc:
        _raise_mapped_rpc_error(exc)

    return await get_hr_job_template(db, job_id, hr_user_id)


async def save_hr_job_template_questions(
    db: SupabaseClient,
    job_id: str,
    hr_user_id: str,
    questions_input: List[TemplateQuestionInput],
) -> JobTemplateResponse:
    job = await _get_owned_job(db, job_id, hr_user_id)
    tpl = await _get_or_create_template_row(db, job, hr_user_id)
    if tpl.get("status") == "locked":
        raise AppError(
            "This template is locked because a candidate has already started the assessment.",
            status.HTTP_409_CONFLICT,
            "TEMPLATE_LOCKED",
        )

    rpc_questions: List[Dict[str, Any]] = []
    for q in questions_input:
        norm_key, _ = normalize_skill(q.skill_name)
        rpc_questions.append(
            {
                "skill_name": q.skill_name,
                "normalized_skill_key": norm_key or q.skill_name.lower().strip(),
                "difficulty": q.difficulty,
                "question_text": q.question_text,
                "options": [{"key": o.key, "text": o.text} for o in q.options],
                "correct_option": q.correct_option,
                "explanation": q.explanation,
                "source": q.source,
            }
        )

    try:
        await db.rpc(
            "replace_job_template_questions",
            {
                "p_template_id": str(tpl["id"]),
                "p_hr_user_id": hr_user_id,
                "p_model_used": tpl.get("model_used"),
                "p_questions": rpc_questions,
            },
        )
    except AppError as exc:
        _raise_mapped_rpc_error(exc)

    return await get_hr_job_template(db, job_id, hr_user_id)


async def replace_single_template_question_ai(
    db: SupabaseClient,
    job_id: str,
    hr_user_id: str,
    request: ReplaceSingleQuestionAIRequest,
) -> JobTemplateResponse:
    job = await _get_owned_job(db, job_id, hr_user_id)
    tpl = await _get_or_create_template_row(db, job, hr_user_id)
    if tpl.get("status") == "locked":
        raise AppError(
            "This template is locked because a candidate has already started the assessment.",
            status.HTTP_409_CONFLICT,
            "TEMPLATE_LOCKED",
        )

    rows = await db.select_many(
        "job_assessment_template_questions",
        filters={"template_id": f"eq.{tpl['id']}"},
        columns=_TEMPLATE_Q_FIELDS,
        order="order_index.asc",
    )
    target_idx = next(
        (i for i, r in enumerate(rows) if int(r.get("order_index") or 0) == request.order_index),
        None,
    )
    if target_idx is None:
        raise AppError(
            "Target question was not found in this template.",
            status.HTTP_404_NOT_FOUND,
            "TEMPLATE_QUESTION_NOT_FOUND",
        )

    target_row = rows[target_idx]
    target_skill = (request.skill_name or str(target_row.get("skill_name") or "")).strip()
    target_diff: DifficultyLevel = (
        request.difficulty or str(target_row.get("difficulty") or "Intermediate")  # type: ignore[assignment]
    )
    other_stems = [str(r.get("question_text") or "") for i, r in enumerate(rows) if i != target_idx]

    replacement, model_used = await asyncio.to_thread(
        generate_single_replacement_mcq,
        job_title=str(job.get("title") or ""),
        job_description=str(job.get("description") or ""),
        target_skill=target_skill,
        target_difficulty=target_diff,
        experience_level=job.get("experience_level"),
        existing_questions=other_stems,
        guidance=request.guidance,
    )

    updated_list: List[Dict[str, Any]] = []
    for i, r in enumerate(rows):
        if i == target_idx:
            updated_list.append(replacement)
        else:
            updated_list.append(
                {
                    "skill_name": str(r.get("skill_name") or ""),
                    "normalized_skill_key": str(r.get("normalized_skill_key") or ""),
                    "difficulty": str(r.get("difficulty") or "Intermediate"),
                    "question_text": str(r.get("question_text") or ""),
                    "options": list(r.get("options") or []),
                    "correct_option": str(r.get("correct_option") or "A"),
                    "explanation": str(r.get("explanation") or ""),
                    "source": str(r.get("source") or "ai_generated"),
                }
            )

    try:
        await db.rpc(
            "replace_job_template_questions",
            {
                "p_template_id": str(tpl["id"]),
                "p_hr_user_id": hr_user_id,
                "p_model_used": model_used,
                "p_questions": updated_list,
            },
        )
    except AppError as exc:
        _raise_mapped_rpc_error(exc)

    return await get_hr_job_template(db, job_id, hr_user_id)


async def approve_hr_job_template(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobTemplateResponse:
    job = await _get_owned_job(db, job_id, hr_user_id)
    tpl = await _get_or_create_template_row(db, job, hr_user_id)
    if tpl.get("status") == "locked":
        return await get_hr_job_template(db, job_id, hr_user_id)

    questions = await db.select_many(
        "job_assessment_template_questions",
        filters={"template_id": f"eq.{tpl['id']}"},
        columns=_TEMPLATE_Q_FIELDS,
        order="order_index.asc",
    )
    val_errors = _validate_template_questions(questions)
    if val_errors:
        raise AppError(
            message=val_errors[0],
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="TEMPLATE_VALIDATION_FAILED",
            details={"errors": val_errors[:10]},
        )

    updated_rows = await db.update(
        "job_assessment_templates",
        filters={
            "id": f"eq.{tpl['id']}",
            "hr_user_id": f"eq.{hr_user_id}",
            "status": "eq.draft",
        },
        payload={
            "status": "approved",
            "approved_at": datetime.now(timezone.utc).isoformat(),
            "approved_by": hr_user_id,
        },
    )
    if not updated_rows:
        latest = await db.select_one(
            "job_assessment_templates",
            filters={"id": f"eq.{tpl['id']}", "hr_user_id": f"eq.{hr_user_id}"},
            columns="status",
        )
        if latest and latest.get("status") == "locked":
            return await get_hr_job_template(db, job_id, hr_user_id)
        raise AppError(
            "Template status changed concurrently. Please refresh and try again.",
            status.HTTP_409_CONFLICT,
            "TEMPLATE_STATE_CONFLICT",
        )
    return await get_hr_job_template(db, job_id, hr_user_id)


async def unlock_draft_hr_job_template(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobTemplateResponse:
    """Move an approved (not locked) template back to draft for HR editing."""
    job = await _get_owned_job(db, job_id, hr_user_id)
    tpl = await _get_or_create_template_row(db, job, hr_user_id)
    if tpl.get("status") == "locked":
        raise AppError(
            "This template is locked because candidates have already attempted it.",
            status.HTTP_409_CONFLICT,
            "TEMPLATE_LOCKED",
        )
    if tpl.get("status") == "approved":
        await db.update(
            "job_assessment_templates",
            filters={"id": f"eq.{tpl['id']}", "hr_user_id": f"eq.{hr_user_id}"},
            payload={"status": "draft", "approved_at": None, "approved_by": None},
        )
    return await get_hr_job_template(db, job_id, hr_user_id)


# ---------------------------------------------------------------------------
# Student Application, Instructions, Attempt, Autosave, Submit, Result & Events
# ---------------------------------------------------------------------------


async def apply_student_to_job(
    db: SupabaseClient,
    job_id: str,
    student_user_id: str,
    use_saved_cv: bool = True,
) -> ApplyForJobResponse:
    safe_job_id = _validate_uuid(job_id, "job")
    cv_path: Optional[str] = None
    if use_saved_cv:
        profile = await db.select_one(
            "student_profiles",
            filters={"user_id": f"eq.{student_user_id}"},
            columns="cv_storage_path",
        )
        raw_path = profile.get("cv_storage_path") if profile else None
        if raw_path:
            assert_owner_path(str(raw_path), student_user_id)
            cv_path = str(raw_path)

    try:
        rpc_res = await db.rpc(
            "apply_for_job",
            {
                "p_job_id": safe_job_id,
                "p_student_user_id": student_user_id,
                "p_cv_storage_path": cv_path,
            },
        )
    except AppError as exc:
        _raise_mapped_rpc_error(exc)

    res = rpc_res if isinstance(rpc_res, dict) else {}
    req_assessment = bool(res.get("assessment_required"))
    msg = (
        "Application submitted! Please complete the 15-minute, 30-MCQ assessment when you are ready."
        if req_assessment
        else "Application submitted successfully!"
    )
    return ApplyForJobResponse(
        applicant_id=str(res.get("applicant_id") or ""),
        job_id=safe_job_id,
        status=str(res.get("status") or "applied"),
        assessment_required=req_assessment,
        assessment_id=str(res["assessment_id"]) if res.get("assessment_id") else None,
        message=msg,
    )


async def get_student_job_assessment_instructions(
    db: SupabaseClient,
    job_id: str,
    student_user_id: str,
) -> JobAssessmentInstructionsResponse:
    safe_job_id = _validate_uuid(job_id, "job")
    job = await db.select_one(
        "jobs",
        filters={"id": f"eq.{safe_job_id}", "status": "eq.open"},
        columns="id,hr_user_id,title,experience_level,assessment_required",
    )
    if not job:
        raise AppError("Job posting not found or no longer open.", status.HTTP_404_NOT_FOUND, "JOB_NOT_FOUND")

    company_name: Optional[str] = None
    if job.get("hr_user_id"):
        hr_prof = await db.select_one(
            "hr_profiles",
            filters={"user_id": f"eq.{job['hr_user_id']}"},
            columns="company_name",
        )
        if hr_prof and hr_prof.get("company_name"):
            company_name = str(hr_prof["company_name"]).strip()

    tpl = await db.select_one(
        "job_assessment_templates",
        filters={"job_id": f"eq.{safe_job_id}"},
        columns="id,status",
    )
    ready = bool(tpl and tpl.get("status") in ("approved", "locked"))

    applicant = await db.select_one(
        "applicants",
        filters={"job_id": f"eq.{safe_job_id}", "student_user_id": f"eq.{student_user_id}"},
        columns="id,status,assessment_id",
    )

    assessment_row: Optional[Dict[str, Any]] = None
    if applicant and applicant.get("assessment_id"):
        raw_a = await db.select_one(
            "assessments",
            filters={
                "id": f"eq.{applicant['assessment_id']}",
                "student_user_id": f"eq.{student_user_id}",
            },
            columns=_ASSESSMENT_FIELDS,
        )
        if raw_a:
            assessment_row = await _lazy_auto_finalize_if_overdue(db, raw_a)

    app_status = normalize_recruitment_status(applicant["status"]) if applicant else None
    raw_app_status = str(applicant["status"]) if applicant else None
    ass_status, _in_prog = (
        _derive_assessment_state(True, assessment_row) if applicant else (None, False)
    )
    already_started = bool(assessment_row)
    result_available = ass_status == "completed"
    can_start = bool(
        applicant
        and raw_app_status in _ELIGIBLE_TO_START
        and ready
        and (not assessment_row or assessment_row.get("status") == "in_progress")
    )

    return JobAssessmentInstructionsResponse(
        job_id=safe_job_id,
        job_title=str(job.get("title") or ""),
        company_name=company_name,
        experience_level=job.get("experience_level"),
        question_count=JOB_ASSESSMENT_QUESTION_COUNT,
        duration_mins=JOB_ASSESSMENT_DURATION_MINS,
        total_marks=JOB_ASSESSMENT_TOTAL_MARKS,
        pass_threshold=70.0,
        borderline_threshold=50.0,
        applicant_id=str(applicant["id"]) if applicant else None,
        applicant_status=app_status,
        assessment_id=str(assessment_row["id"]) if assessment_row else None,
        assessment_status=ass_status,
        assessment_ready=ready,
        already_started=already_started,
        can_start=can_start,
        result_available=result_available,
        rules=[
            "30 multiple-choice questions worth 1 mark each (30 total marks).",
            "15-minute strict countdown timer starts the moment you click Start Assessment.",
            "Only ONE attempt is permitted per job application. No reattempts.",
            "Your answers are automatically saved as you progress.",
            "When the timer hits 00:00, your previously saved answers are automatically submitted.",
            "Correct answers and explanations are never shown to applicants.",
            "Tab switches and window focus changes are logged as advisory signals for recruiters only.",
        ],
    )


async def _load_job_assessment_session(
    db: SupabaseClient,
    assessment_row: Dict[str, Any],
    *,
    already_started: bool = False,
) -> JobAssessmentSessionResponse:
    job = await db.select_one(
        "jobs",
        filters={"id": f"eq.{assessment_row['job_id']}"},
        columns="id,hr_user_id,title",
    )
    company_name: Optional[str] = None
    if job and job.get("hr_user_id"):
        hr_prof = await db.select_one(
            "hr_profiles",
            filters={"user_id": f"eq.{job['hr_user_id']}"},
            columns="company_name",
        )
        if hr_prof and hr_prof.get("company_name"):
            company_name = str(hr_prof["company_name"]).strip()

    questions = await db.select_many(
        "assessment_questions",
        filters={"assessment_id": f"eq.{assessment_row['id']}"},
        columns=_STUDENT_Q_FIELDS,
        order="order_index.asc",
    )
    responses = await db.select_many(
        "assessment_responses",
        filters={"assessment_id": f"eq.{assessment_row['id']}"},
        columns="question_id,selected_option",
    )
    saved_answers = {
        str(r["question_id"]): str(r["selected_option"])
        for r in responses
        if r.get("question_id") and r.get("selected_option") in ("A", "B", "C", "D")
    }

    now = datetime.now(timezone.utc)
    expires_at = _parse_dt(assessment_row.get("expires_at"))
    remaining = max(0, int((expires_at - now).total_seconds())) if expires_at else 0

    return JobAssessmentSessionResponse(
        assessment_id=str(assessment_row["id"]),
        job_id=str(assessment_row["job_id"]),
        job_title=str(job.get("title") if job else ""),
        company_name=company_name,
        status=str(assessment_row.get("status") or "in_progress"),
        question_count=int(assessment_row.get("question_count") or JOB_ASSESSMENT_QUESTION_COUNT),
        duration_mins=JOB_ASSESSMENT_DURATION_MINS,
        total_marks=JOB_ASSESSMENT_TOTAL_MARKS,
        started_at=_parse_dt(assessment_row.get("started_at")),
        expires_at=expires_at,
        server_now=now,
        remaining_seconds=remaining,
        already_started=already_started,
        questions=[
            JobAssessmentQuestionPublic(
                id=str(q["id"]),
                order_index=int(q.get("order_index") or 0),
                skill_name=str(q.get("skill_name") or ""),
                difficulty=str(q.get("difficulty") or "Intermediate"),  # type: ignore[arg-type]
                question_text=str(q.get("question_text") or ""),
                options=_parse_options_public(q.get("options")),
            )
            for q in sorted(questions, key=lambda r: int(r.get("order_index") or 0))
        ],
        saved_answers=saved_answers,  # type: ignore[arg-type]
    )


async def start_student_job_assessment(
    db: SupabaseClient, job_id: str, student_user_id: str
) -> JobAssessmentSessionResponse:
    safe_job_id = _validate_uuid(job_id, "job")
    try:
        rpc_res = await db.rpc(
            "start_job_assessment",
            {"p_job_id": safe_job_id, "p_student_user_id": student_user_id},
        )
    except AppError as exc:
        _raise_mapped_rpc_error(exc)

    res = rpc_res if isinstance(rpc_res, dict) else {}
    aid = str(res.get("assessment_id") or "")
    row = await db.select_one(
        "assessments",
        filters={"id": f"eq.{aid}", "student_user_id": f"eq.{student_user_id}"},
        columns=_ASSESSMENT_FIELDS,
    )
    if not row:
        raise AppError("Assessment attempt could not be loaded.", status.HTTP_500_INTERNAL_SERVER_ERROR, "ASSESSMENT_LOAD_FAILED")

    row = await _lazy_auto_finalize_if_overdue(db, row)
    if row.get("status") in ("submitted", "evaluated"):
        raise AppError(
            "Your assessment time has ended and your attempt has been submitted.",
            status.HTTP_409_CONFLICT,
            "ASSESSMENT_ALREADY_COMPLETED",
        )
    return await _load_job_assessment_session(db, row, already_started=bool(res.get("already_started")))


async def get_student_job_assessment_session(
    db: SupabaseClient, assessment_id: str, student_user_id: str
) -> JobAssessmentSessionResponse:
    safe_id = _validate_uuid(assessment_id, "assessment")
    row = await db.select_one(
        "assessments",
        filters={
            "id": f"eq.{safe_id}",
            "student_user_id": f"eq.{student_user_id}",
            "assessment_type": "eq.job_assigned",
        },
        columns=_ASSESSMENT_FIELDS,
    )
    if not row:
        raise AppError("Assessment not found.", status.HTTP_404_NOT_FOUND, "ASSESSMENT_NOT_FOUND")
    row = await _lazy_auto_finalize_if_overdue(db, row)
    if row.get("status") in ("submitted", "evaluated"):
        raise AppError(
            "This assessment has already been submitted.",
            status.HTTP_409_CONFLICT,
            "ASSESSMENT_ALREADY_COMPLETED",
        )
    return await _load_job_assessment_session(db, row, already_started=True)


async def save_student_job_assessment_progress(
    db: SupabaseClient,
    assessment_id: str,
    student_user_id: str,
    answers: List[AnswerItem],
) -> Dict[str, Any]:
    safe_id = _validate_uuid(assessment_id, "assessment")
    payload = [
        {"question_id": a.question_id, "selected_option": a.selected_option}
        for a in answers
    ]
    try:
        saved_count = await db.rpc(
            "save_job_assessment_progress",
            {
                "p_assessment_id": safe_id,
                "p_student_user_id": student_user_id,
                "p_answers": payload,
            },
        )
    except AppError as exc:
        if getattr(exc, "rpc_code", None) == "ASSESSMENT_EXPIRED":
            raw_a = await db.select_one(
                "assessments",
                filters={"id": f"eq.{safe_id}", "student_user_id": f"eq.{student_user_id}"},
                columns=_ASSESSMENT_FIELDS,
            )
            if raw_a:
                await _lazy_auto_finalize_if_overdue(db, raw_a)
        _raise_mapped_rpc_error(exc)
    return {"saved_count": int(saved_count or 0), "status": "in_progress"}


async def submit_student_job_assessment(
    db: SupabaseClient,
    assessment_id: str,
    student_user_id: str,
    answers: List[AnswerItem],
) -> JobAssessmentStudentResultResponse:
    safe_id = _validate_uuid(assessment_id, "assessment")
    row = await db.select_one(
        "assessments",
        filters={
            "id": f"eq.{safe_id}",
            "student_user_id": f"eq.{student_user_id}",
            "assessment_type": "eq.job_assigned",
        },
        columns=_ASSESSMENT_FIELDS,
    )
    if not row:
        raise AppError("Assessment not found.", status.HTTP_404_NOT_FOUND, "ASSESSMENT_NOT_FOUND")

    # If overdue, finalize using ONLY previously saved answers (zero grace!)
    if _is_overdue(row):
        await _lazy_auto_finalize_if_overdue(db, row)
        return await get_student_job_assessment_result(db, safe_id, student_user_id)

    payload = [
        {"question_id": a.question_id, "selected_option": a.selected_option}
        for a in answers
    ]
    try:
        await db.rpc(
            "submit_job_assessment",
            {
                "p_assessment_id": safe_id,
                "p_student_user_id": student_user_id,
                "p_answers": payload,
            },
        )
    except AppError as exc:
        if getattr(exc, "rpc_code", None) == "ASSESSMENT_EXPIRED":
            # Race at boundary: finalize using saved answers only
            await _lazy_auto_finalize_if_overdue(db, row)
            return await get_student_job_assessment_result(db, safe_id, student_user_id)
        _raise_mapped_rpc_error(exc)

    return await get_student_job_assessment_result(db, safe_id, student_user_id)


async def get_student_job_assessment_result(
    db: SupabaseClient, assessment_id: str, student_user_id: str
) -> JobAssessmentStudentResultResponse:
    """Strictly non-leaking student result: marks/30, %, band, and completion message ONLY."""
    safe_id = _validate_uuid(assessment_id, "assessment")
    row = await db.select_one(
        "assessments",
        filters={
            "id": f"eq.{safe_id}",
            "student_user_id": f"eq.{student_user_id}",
            "assessment_type": "eq.job_assigned",
        },
        columns=_ASSESSMENT_FIELDS,
    )
    if not row:
        raise AppError("Assessment not found.", status.HTTP_404_NOT_FOUND, "ASSESSMENT_NOT_FOUND")

    row = await _lazy_auto_finalize_if_overdue(db, row)
    if row.get("status") not in ("submitted", "evaluated"):
        raise AppError(
            "Results are available only after the assessment is submitted.",
            status.HTTP_409_CONFLICT,
            "ASSESSMENT_NOT_SUBMITTED",
        )

    res = await db.select_one(
        "assessment_results",
        filters={"assessment_id": f"eq.{safe_id}", "student_user_id": f"eq.{student_user_id}"},
        columns="marks_obtained,total_marks,overall_score,result_band,evaluated_at",
    )
    if not res:
        raise AppError("Result not available yet.", status.HTTP_404_NOT_FOUND, "RESULT_NOT_FOUND")

    job = await db.select_one(
        "jobs",
        filters={"id": f"eq.{row['job_id']}"},
        columns="id,hr_user_id,title",
    )
    company_name: Optional[str] = None
    if job and job.get("hr_user_id"):
        hr_prof = await db.select_one(
            "hr_profiles",
            filters={"user_id": f"eq.{job['hr_user_id']}"},
            columns="company_name",
        )
        if hr_prof and hr_prof.get("company_name"):
            company_name = str(hr_prof["company_name"]).strip()

    return JobAssessmentStudentResultResponse(
        assessment_id=safe_id,
        job_id=str(row["job_id"]),
        job_title=str(job.get("title") if job else ""),
        company_name=company_name,
        marks_obtained=int(res.get("marks_obtained") or 0),
        total_marks=int(res.get("total_marks") or JOB_ASSESSMENT_TOTAL_MARKS),
        overall_score=float(res.get("overall_score") or 0.0),
        result_band=str(res.get("result_band") or "FAIL"),  # type: ignore[arg-type]
        auto_submitted=bool(row.get("auto_submitted")),
        submitted_at=_parse_dt(row.get("submitted_at")),
        message=_COMPLETION_MESSAGE,
    )


async def record_integrity_event(
    db: SupabaseClient,
    assessment_id: str,
    student_user_id: str,
    payload: IntegrityEventRequest,
) -> Dict[str, Any]:
    """Record an advisory integrity event without modifying scores or status."""
    safe_id = _validate_uuid(assessment_id, "assessment")
    row = await db.select_one(
        "assessments",
        filters={
            "id": f"eq.{safe_id}",
            "student_user_id": f"eq.{student_user_id}",
            "assessment_type": "eq.job_assigned",
        },
        columns="id,status",
    )
    if not row:
        raise AppError("Assessment not found.", status.HTTP_404_NOT_FOUND, "ASSESSMENT_NOT_FOUND")
    if row.get("status") != "in_progress":
        return {"recorded": False, "status": row.get("status")}

    # Sanitize metadata size/keys so client cannot store bloated payloads
    safe_meta: Dict[str, Any] = {}
    for k, v in list((payload.metadata or {}).items())[:8]:
        if isinstance(v, (str, int, float, bool)) or v is None:
            safe_meta[str(k)[:40]] = v if not isinstance(v, str) else v[:160]

    await db.insert_one(
        "assessment_integrity_events",
        {
            "assessment_id": safe_id,
            "student_user_id": student_user_id,
            "event_type": payload.event_type,
            "metadata": safe_meta,
        },
    )
    return {"recorded": True}


# ---------------------------------------------------------------------------
# Phase 4: Student "My Applications" Tracking (Strictly Student-Safe)
# ---------------------------------------------------------------------------


async def list_student_applications(
    db: SupabaseClient, student_user_id: str
) -> StudentApplicationsListResponse:
    """Return every application submitted by the authenticated student only.

    SECURITY: Never exposes HR-only notes, answer keys, question explanations,
    integrity signals, or recruiter user IDs.
    """
    app_rows = await db.select_many(
        "applicants",
        filters={"student_user_id": f"eq.{student_user_id}"},
        columns="id,job_id,student_user_id,status,assessment_id,applied_at,updated_by_hr_at",
        order="applied_at.desc",
    )
    if not app_rows:
        return StudentApplicationsListResponse(applications=[], total=0)

    job_ids = sorted({str(a["job_id"]) for a in app_rows if a.get("job_id")})
    jobs = (
        await db.select_many(
            "jobs",
            filters={"id": f"in.({','.join(job_ids)})"},
            columns="id,hr_user_id,title,assessment_required",
        )
        if job_ids
        else []
    )
    job_map = {str(j["id"]): j for j in jobs}

    hr_ids = sorted({str(j["hr_user_id"]) for j in jobs if j.get("hr_user_id")})
    company_map: Dict[str, str] = {}
    if hr_ids:
        profiles = await db.select_many(
            "hr_profiles",
            filters={"user_id": f"in.({','.join(hr_ids)})"},
            columns="user_id,company_name",
        )
        for p in profiles:
            name = (p.get("company_name") or "").strip()
            if name:
                company_map[str(p["user_id"])] = name

    assessment_ids = sorted(
        {str(a["assessment_id"]) for a in app_rows if a.get("assessment_id")}
    )
    assessments_map: Dict[str, Dict[str, Any]] = {}
    results_map: Dict[str, Dict[str, Any]] = {}
    if assessment_ids:
        a_rows = await db.select_many(
            "assessments",
            filters={
                "id": f"in.({','.join(assessment_ids)})",
                "student_user_id": f"eq.{student_user_id}",
            },
            columns=_ASSESSMENT_FIELDS,
        )
        for ar in a_rows:
            finalized = await _lazy_auto_finalize_if_overdue(db, ar)
            assessments_map[str(finalized["id"])] = finalized

        res_rows = await db.select_many(
            "assessment_results",
            filters={
                "assessment_id": f"in.({','.join(assessment_ids)})",
                "student_user_id": f"eq.{student_user_id}",
            },
            columns="assessment_id,overall_score,marks_obtained,total_marks,result_band",
        )
        for rr in res_rows:
            results_map[str(rr["assessment_id"])] = rr

    items: List[StudentApplicationItem] = []
    for a in app_rows:
        jid = str(a.get("job_id") or "")
        j_row = job_map.get(jid, {})
        req_assessment = bool(j_row.get("assessment_required"))
        aid = str(a["assessment_id"]) if a.get("assessment_id") else None
        a_row = assessments_map.get(aid) if aid else None
        r_row = results_map.get(aid) if aid else None

        app_status = normalize_recruitment_status(a.get("status"))
        meta = _STATUS_METADATA[app_status]
        ass_status, ass_in_progress = _derive_assessment_state(req_assessment, a_row)

        applied_at = _parse_dt(a.get("applied_at"))
        updated_at = _parse_dt(a.get("updated_by_hr_at")) or applied_at
        if a_row and a_row.get("submitted_at"):
            sub_dt = _parse_dt(a_row.get("submitted_at"))
            if sub_dt and (updated_at is None or sub_dt > updated_at):
                updated_at = sub_dt

        hr_id = str(j_row.get("hr_user_id") or "")
        items.append(
            StudentApplicationItem(
                applicant_id=str(a["id"]),
                job_id=jid,
                job_title=str(j_row.get("title") or "Job Position"),
                company_name=company_map.get(hr_id),
                applied_at=applied_at,
                updated_at=updated_at,
                assessment_required=req_assessment,
                assessment_id=aid,
                assessment_status=ass_status,
                assessment_in_progress=ass_in_progress,
                marks_obtained=(
                    int(r_row["marks_obtained"])
                    if r_row and r_row.get("marks_obtained") is not None and ass_status == "completed"
                    else None
                ),
                total_marks=(
                    int(r_row["total_marks"])
                    if r_row and r_row.get("total_marks") is not None and ass_status == "completed"
                    else None
                ),
                overall_score=(
                    float(r_row["overall_score"])
                    if r_row and r_row.get("overall_score") is not None and ass_status == "completed"
                    else None
                ),
                result_band=(
                    str(r_row["result_band"])
                    if r_row and r_row.get("result_band") and ass_status == "completed"
                    else None
                ),  # type: ignore[arg-type]
                auto_submitted=bool(a_row.get("auto_submitted")) if a_row else False,
                submitted_at=_parse_dt(a_row.get("submitted_at")) if a_row else None,
                application_status=app_status,
                status_label=meta["label"],
                status_description=meta["description"],
                timeline_stage=meta["stage"],
                is_terminal=meta["terminal"],
            )
        )

    items.sort(
        key=lambda x: x.applied_at or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return StudentApplicationsListResponse(applications=items, total=len(items))


# ---------------------------------------------------------------------------
# HR Applicants Dashboard, Filtering, Sorting, Comparison & Detailed Review
# ---------------------------------------------------------------------------


async def list_hr_applicants(
    db: SupabaseClient,
    hr_user_id: str,
    *,
    job_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    result_band: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: ApplicantSortBy = "applied_desc",
) -> HRApplicantsListResponse:
    hr_jobs = await db.select_many(
        "jobs",
        filters={"hr_user_id": f"eq.{hr_user_id}"},
        columns="id,title,assessment_required",
        order="created_at.desc",
    )
    job_options = [
        HRApplicantJobOption(
            id=str(j["id"]),
            title=str(j.get("title") or ""),
            assessment_required=bool(j.get("assessment_required")),
        )
        for j in hr_jobs
    ]
    if not hr_jobs:
        return HRApplicantsListResponse(applicants=[], total=0, counts_by_status={}, jobs=[])

    job_map = {str(j["id"]): j for j in hr_jobs}
    target_job_ids = list(job_map.keys())
    if job_id:
        safe_jid = _validate_uuid(job_id, "job")
        if safe_jid not in job_map:
            raise AppError(
                "You do not have permission to view applicants for this job.",
                status.HTTP_403_FORBIDDEN,
                "JOB_OWNERSHIP_REQUIRED",
            )
        target_job_ids = [safe_jid]

    applicants = await db.select_many(
        "applicants",
        filters={"job_id": f"in.({','.join(target_job_ids)})"},
        columns="id,job_id,student_user_id,cv_storage_path,status,assessment_id,applied_at,updated_by_hr_at",
        order="applied_at.desc",
    )
    if not applicants:
        return HRApplicantsListResponse(
            applicants=[],
            total=0,
            counts_by_status={},
            counts_by_assessment={},
            jobs=job_options,
        )

    student_ids = sorted({str(a["student_user_id"]) for a in applicants if a.get("student_user_id")})
    users = (
        await db.select_many(
            "users",
            filters={"id": f"in.({','.join(student_ids)})"},
            columns="id,full_name,email",
        )
        if student_ids
        else []
    )
    user_map = {str(u["id"]): u for u in users}

    assessment_ids = sorted({str(a["assessment_id"]) for a in applicants if a.get("assessment_id")})
    assessments_map: Dict[str, Dict[str, Any]] = {}
    results_map: Dict[str, Dict[str, Any]] = {}
    integrity_counts: Dict[str, int] = {}

    if assessment_ids:
        a_rows = await db.select_many(
            "assessments",
            filters={"id": f"in.({','.join(assessment_ids)})"},
            columns=_ASSESSMENT_FIELDS,
        )
        any_finalized = False
        for ar in a_rows:
            prev_status = ar.get("status")
            finalized = await _lazy_auto_finalize_if_overdue(db, ar)
            if finalized.get("status") != prev_status:
                any_finalized = True
            assessments_map[str(finalized["id"])] = finalized

        res_rows = await db.select_many(
            "assessment_results",
            filters={"assessment_id": f"in.({','.join(assessment_ids)})"},
            columns="assessment_id,overall_score,marks_obtained,total_marks,result_band",
        )
        for rr in res_rows:
            results_map[str(rr["assessment_id"])] = rr

        ev_rows = await db.select_many(
            "assessment_integrity_events",
            filters={"assessment_id": f"in.({','.join(assessment_ids)})"},
            columns="assessment_id",
        )
        for ev in ev_rows:
            aid = str(ev["assessment_id"])
            integrity_counts[aid] = integrity_counts.get(aid, 0) + 1

        if any_finalized:
            applicants = await db.select_many(
                "applicants",
                filters={"job_id": f"in.({','.join(target_job_ids)})"},
                columns="id,job_id,student_user_id,cv_storage_path,status,assessment_id,applied_at,updated_by_hr_at",
                order="applied_at.desc",
            )

    items: List[HRApplicantSummaryItem] = []
    counts_by_status: Dict[str, int] = {}
    counts_by_assessment: Dict[str, int] = {"pending": 0, "completed": 0, "not_required": 0}
    for a in applicants:
        aid = str(a["assessment_id"]) if a.get("assessment_id") else None
        a_row = assessments_map.get(aid) if aid else None
        r_row = results_map.get(aid) if aid else None
        u_row = user_map.get(str(a["student_user_id"]), {})
        j_row = job_map.get(str(a["job_id"]), {})
        req_assessment = bool(j_row.get("assessment_required"))
        st = normalize_recruitment_status(a.get("status"))
        ass_status, ass_in_progress = _derive_assessment_state(req_assessment, a_row)
        counts_by_status[st] = counts_by_status.get(st, 0) + 1
        if ass_status == "completed":
            counts_by_assessment["completed"] += 1
        elif ass_status == "pending":
            counts_by_assessment["pending"] += 1
        else:
            counts_by_assessment["not_required"] += 1

        items.append(
            HRApplicantSummaryItem(
                applicant_id=str(a["id"]),
                job_id=str(a["job_id"]),
                job_title=str(j_row.get("title") or ""),
                student_name=str(u_row.get("full_name") or "Candidate"),
                student_email=str(u_row.get("email") or ""),
                applied_at=_parse_dt(a.get("applied_at")),
                cv_available=bool(a.get("cv_storage_path")),
                status=st,
                assessment_required=req_assessment,
                assessment_id=aid,
                assessment_status=ass_status,
                assessment_in_progress=ass_in_progress,
                marks_obtained=int(r_row["marks_obtained"]) if r_row and r_row.get("marks_obtained") is not None else None,
                total_marks=int(r_row["total_marks"]) if r_row and r_row.get("total_marks") is not None else None,
                overall_score=float(r_row["overall_score"]) if r_row and r_row.get("overall_score") is not None else None,
                result_band=str(r_row["result_band"]) if r_row and r_row.get("result_band") else None,  # type: ignore[arg-type]
                auto_submitted=bool(a_row.get("auto_submitted")) if a_row else False,
                submitted_at=_parse_dt(a_row.get("submitted_at")) if a_row else None,
                integrity_event_count=integrity_counts.get(aid, 0) if aid else 0,
                updated_by_hr_at=_parse_dt(a.get("updated_by_hr_at")),
            )
        )

    # Apply filters (normalize status filter so legacy aliases match cleanly too)
    filtered = items
    if status_filter and status_filter != "all":
        norm_filter = status_filter.strip().lower()
        if norm_filter == "assessment_pending":
            filtered = [x for x in filtered if x.assessment_status == "pending"]
        elif norm_filter == "assessment_completed":
            filtered = [x for x in filtered if x.assessment_status == "completed"]
        else:
            canonical_filter = normalize_recruitment_status(norm_filter)
            filtered = [x for x in filtered if x.status == canonical_filter]
    if result_band and result_band != "all":
        filtered = [x for x in filtered if x.result_band == result_band.upper()]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            x
            for x in filtered
            if q in x.student_name.lower()
            or q in x.student_email.lower()
            or q in x.job_title.lower()
        ]

    # Sort deterministically
    if sort_by == "score_desc":
        filtered.sort(key=lambda x: (x.overall_score is None, -(x.overall_score or 0.0)))
    elif sort_by == "score_asc":
        filtered.sort(key=lambda x: (x.overall_score is None, x.overall_score or 0.0))
    elif sort_by == "name_asc":
        filtered.sort(key=lambda x: x.student_name.lower())
    else:
        filtered.sort(
            key=lambda x: x.applied_at or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )

    return HRApplicantsListResponse(
        applicants=filtered,
        total=len(filtered),
        counts_by_status=counts_by_status,
        counts_by_assessment=counts_by_assessment,
        jobs=job_options,
    )


async def get_hr_applicant_detail(
    db: SupabaseClient,
    applicant_id: str,
    hr_user_id: str,
    storage: Optional[SupabaseStorageService] = None,
) -> HRApplicantDetailResponse:
    safe_aid = _validate_uuid(applicant_id, "applicant")
    app_row = await db.select_one(
        "applicants",
        filters={"id": f"eq.{safe_aid}"},
        columns="id,job_id,student_user_id,cv_storage_path,status,assessment_id,applied_at,updated_by_hr_at",
    )
    if not app_row:
        raise AppError("Applicant not found.", status.HTTP_404_NOT_FOUND, "APPLICANT_NOT_FOUND")

    job = await _get_owned_job(db, str(app_row["job_id"]), hr_user_id)
    user = await db.select_one(
        "users",
        filters={"id": f"eq.{app_row['student_user_id']}"},
        columns="id,full_name,email",
    )

    cv_signed_url: Optional[str] = None
    cv_ttl: Optional[int] = None
    cv_path = app_row.get("cv_storage_path")
    if cv_path and storage is not None:
        try:
            cv_signed_url, cv_ttl = await storage.create_signed_url(str(cv_path))
        except Exception as exc:
            logger.warning("Could not sign applicant CV URL: %s", type(exc).__name__)

    assessment_id = str(app_row["assessment_id"]) if app_row.get("assessment_id") else None
    a_row: Optional[Dict[str, Any]] = None
    res_row: Optional[Dict[str, Any]] = None
    integrity_events: List[HRIntegrityEventItem] = []
    question_reviews: List[HRQuestionReviewItem] = []

    if assessment_id:
        raw_a = await db.select_one(
            "assessments",
            filters={"id": f"eq.{assessment_id}"},
            columns=_ASSESSMENT_FIELDS,
        )
        if raw_a:
            prev_status = raw_a.get("status")
            a_row = await _lazy_auto_finalize_if_overdue(db, raw_a)
            if a_row.get("status") != prev_status:
                refreshed_app = await db.select_one(
                    "applicants",
                    filters={"id": f"eq.{safe_aid}"},
                    columns="id,job_id,student_user_id,cv_storage_path,status,assessment_id,applied_at,updated_by_hr_at",
                )
                if refreshed_app:
                    app_row = refreshed_app
            res_row = await db.select_one(
                "assessment_results",
                filters={"assessment_id": f"eq.{assessment_id}"},
                columns=_RESULT_FIELDS,
            )
            ev_rows = await db.select_many(
                "assessment_integrity_events",
                filters={"assessment_id": f"eq.{assessment_id}"},
                columns="id,event_type,occurred_at,metadata",
                order="occurred_at.asc",
            )
            for ev in ev_rows:
                occ = _parse_dt(ev.get("occurred_at"))
                if occ:
                    integrity_events.append(
                        HRIntegrityEventItem(
                            id=str(ev["id"]),
                            event_type=str(ev["event_type"]),  # type: ignore[arg-type]
                            occurred_at=occ,
                            metadata=dict(ev.get("metadata") or {}),
                        )
                    )

            if a_row.get("status") in ("submitted", "evaluated"):
                q_rows = await db.select_many(
                    "assessment_questions",
                    filters={"assessment_id": f"eq.{assessment_id}"},
                    columns=_HR_Q_FIELDS,
                    order="order_index.asc",
                )
                resp_rows = await db.select_many(
                    "assessment_responses",
                    filters={"assessment_id": f"eq.{assessment_id}"},
                    columns="question_id,selected_option,is_correct",
                )
                resp_map = {str(r["question_id"]): r for r in resp_rows}
                for q in q_rows:
                    qid = str(q["id"])
                    r = resp_map.get(qid)
                    selected = str(r["selected_option"]) if r and r.get("selected_option") in ("A", "B", "C", "D") else None
                    correct = str(q.get("correct_option") or "A")
                    is_corr = bool(r.get("is_correct")) if r is not None else False
                    question_reviews.append(
                        HRQuestionReviewItem(
                            question_id=qid,
                            order_index=int(q.get("order_index") or 0),
                            skill_name=str(q.get("skill_name") or ""),
                            difficulty=str(q.get("difficulty") or "Intermediate"),  # type: ignore[arg-type]
                            question_text=str(q.get("question_text") or ""),
                            options=_parse_options_template(q.get("options")),
                            selected_option=selected,  # type: ignore[arg-type]
                            correct_option=correct,  # type: ignore[arg-type]
                            is_correct=is_corr,
                            explanation=str(q.get("explanation") or ""),
                        )
                    )

    req_assessment = bool(job.get("assessment_required"))
    detail_ass_status, detail_ass_in_progress = _derive_assessment_state(req_assessment, a_row)

    return HRApplicantDetailResponse(
        applicant_id=str(app_row["id"]),
        job_id=str(app_row["job_id"]),
        job_title=str(job.get("title") or ""),
        student_name=str(user.get("full_name") if user else "Candidate"),
        student_email=str(user.get("email") if user else ""),
        applied_at=_parse_dt(app_row.get("applied_at")),
        cv_available=bool(cv_path),
        cv_signed_url=cv_signed_url,
        cv_signed_url_expires_in=cv_ttl,
        status=normalize_recruitment_status(app_row.get("status")),
        assessment_required=req_assessment,
        assessment_id=assessment_id,
        assessment_status=detail_ass_status,
        assessment_in_progress=detail_ass_in_progress,
        marks_obtained=int(res_row["marks_obtained"]) if res_row and res_row.get("marks_obtained") is not None else None,
        total_marks=int(res_row["total_marks"]) if res_row and res_row.get("total_marks") is not None else None,
        overall_score=float(res_row["overall_score"]) if res_row and res_row.get("overall_score") is not None else None,
        result_band=str(res_row["result_band"]) if res_row and res_row.get("result_band") else None,  # type: ignore[arg-type]
        auto_submitted=bool(a_row.get("auto_submitted")) if a_row else False,
        submitted_at=_parse_dt(a_row.get("submitted_at")) if a_row else None,
        integrity_event_count=len(integrity_events),
        updated_by_hr_at=_parse_dt(app_row.get("updated_by_hr_at")),
        skill_breakdown=dict(res_row.get("skill_breakdown") or {}) if res_row else {},
        strengths=list(res_row.get("strengths") or []) if res_row else [],
        weaknesses=list(res_row.get("weaknesses") or []) if res_row else [],
        recommendations=list(res_row.get("recommendations") or []) if res_row else [],
        ai_feedback=str(res_row["ai_feedback"]) if res_row and res_row.get("ai_feedback") else None,
        integrity_events=integrity_events,
        question_reviews=question_reviews,
    )


async def update_hr_applicant_status(
    db: SupabaseClient,
    applicant_id: str,
    hr_user_id: str,
    new_status: HRRecruitmentStatus,
) -> Dict[str, Any]:
    """Update recruitment decision strictly separate from assessment results."""
    safe_aid = _validate_uuid(applicant_id, "applicant")
    app_row = await db.select_one(
        "applicants",
        filters={"id": f"eq.{safe_aid}"},
        columns="id,job_id,status",
    )
    if not app_row:
        raise AppError("Applicant not found.", status.HTTP_404_NOT_FOUND, "APPLICANT_NOT_FOUND")
    await _get_owned_job(db, str(app_row["job_id"]), hr_user_id)

    now_iso = datetime.now(timezone.utc).isoformat()
    await db.update(
        "applicants",
        filters={"id": f"eq.{safe_aid}"},
        payload={"status": new_status, "updated_by_hr_at": now_iso},
    )
    return {
        "applicant_id": safe_aid,
        "status": new_status,
        "updated_by_hr_at": now_iso,
    }


async def compare_hr_applicants(
    db: SupabaseClient,
    hr_user_id: str,
    applicant_ids: List[str],
) -> HRApplicantCompareResponse:
    deduped = list(dict.fromkeys(aid.strip() for aid in applicant_ids if aid and aid.strip()))
    if len(deduped) < 2 or len(deduped) > 4:
        raise AppError(
            "Select between 2 and 4 unique applicants to compare.",
            status.HTTP_400_BAD_REQUEST,
            "INVALID_COMPARE_COUNT",
        )
    details: List[HRApplicantDetailResponse] = []
    for aid in deduped:
        details.append(await get_hr_applicant_detail(db, aid, hr_user_id, storage=None))
    return HRApplicantCompareResponse(candidates=details)
