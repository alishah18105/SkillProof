"""Business logic for HR Job Management and Student Job Visibility."""

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import status

from app.core.errors import AppError
from app.db.supabase import SupabaseClient
from app.schemas.job import (
    JobCreateRequest,
    JobListResponse,
    JobResponse,
    JobUpdateRequest,
    StudentJobListResponse,
    StudentJobResponse,
)
from app.schemas.skills import JobSkillMatch
from app.services.skill_normalizer import match_student_skills_to_job
from app.services.student_skills_service import get_confirmed_skill_names

JOB_COLUMNS = (
    "id,hr_user_id,title,description,required_skills,optional_skills,"
    "location,employment_type,work_arrangement,experience_level,working_hours,"
    "salary_disclosed,salary_details,assessment_required,assessment_duration_mins,"
    "status,published_at,closed_at,created_at,updated_at"
)

# DB enum `job_status` uses 'open' for published/active postings.
_API_TO_DB_STATUS = {
    "draft": "draft",
    "published": "open",
    "open": "open",
    "closed": "closed",
    "archived": "archived",
}

_DB_TO_API_STATUS = {
    "draft": "draft",
    "open": "published",
    "closed": "closed",
    "archived": "archived",
}


def _validate_job_id(job_id: str) -> str:
    try:
        return str(UUID(job_id))
    except ValueError as exc:
        raise AppError(
            message="Invalid job identifier.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_JOB_ID",
        ) from exc


def _to_db_status(api_status: str) -> str:
    mapped = _API_TO_DB_STATUS.get(api_status.strip().lower())
    if not mapped:
        raise AppError(
            message=f"Unsupported job status filter: '{api_status}'.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_JOB_STATUS",
        )
    return mapped


def _compute_delete_eligibility(
    applicants_count: int,
    assessments_count: int,
    tpl_status: str,
) -> tuple[bool, Optional[str]]:
    if tpl_status == "locked":
        return (
            False,
            "This job has a locked assessment template because candidates have started the assessment. Archive it instead to preserve audit history.",
        )
    if assessments_count > 0:
        return (
            False,
            "This job has candidate assessment attempts on record. Archive it instead to preserve scores and evaluation history.",
        )
    if applicants_count > 0:
        return (
            False,
            "This job has applicant records. Archive it instead to preserve recruitment history.",
        )
    return True, None


def _serialize_hr_job(
    row: Dict[str, Any],
    applicants_count: int = 0,
    template_meta: Optional[Dict[str, Any]] = None,
    assessments_count: int = 0,
) -> JobResponse:
    db_status = str(row.get("status") or "draft")
    salary_disclosed = bool(row.get("salary_disclosed"))
    assessment_required = bool(row.get("assessment_required"))
    tpl_status = str(template_meta["status"]) if template_meta and template_meta.get("status") else "none"
    q_count = int(template_meta.get("q_count") or 0) if template_meta else 0
    assessment_ready = (not assessment_required) or (tpl_status in ("approved", "locked"))
    can_delete, delete_blocked_reason = _compute_delete_eligibility(
        applicants_count=applicants_count,
        assessments_count=assessments_count,
        tpl_status=tpl_status,
    )
    return JobResponse(
        id=str(row["id"]),
        hr_user_id=str(row["hr_user_id"]),
        title=str(row.get("title") or ""),
        description=str(row.get("description") or ""),
        required_skills=list(row.get("required_skills") or []),
        optional_skills=list(row.get("optional_skills") or []),
        employment_type=row.get("employment_type"),
        work_arrangement=row.get("work_arrangement"),
        experience_level=row.get("experience_level"),
        location=row.get("location"),
        working_hours=row.get("working_hours"),
        salary_disclosed=salary_disclosed,
        salary_details=row.get("salary_details") if salary_disclosed else None,
        assessment_required=assessment_required,
        assessment_duration_mins=row.get("assessment_duration_mins"),
        assessment_template_status=tpl_status,  # type: ignore[arg-type]
        assessment_question_count=q_count,
        assessment_ready=assessment_ready,
        status=_DB_TO_API_STATUS.get(db_status, "draft"),  # type: ignore[arg-type]
        applicants_count=applicants_count,
        assessments_count=assessments_count,
        can_delete=can_delete,
        delete_blocked_reason=delete_blocked_reason,
        published_at=row.get("published_at"),
        closed_at=row.get("closed_at"),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
    )


def _serialize_student_job(
    row: Dict[str, Any],
    company_name: Optional[str] = None,
    confirmed_skills: Optional[List[str]] = None,
    assessment_ready: bool = True,
    applicant_meta: Optional[Dict[str, Any]] = None,
) -> StudentJobResponse:
    salary_disclosed = bool(row.get("salary_disclosed"))
    required_skills = list(row.get("required_skills") or [])
    optional_skills = list(row.get("optional_skills") or [])
    match: Optional[JobSkillMatch] = None
    if confirmed_skills:
        computed = match_student_skills_to_job(
            confirmed_skills=confirmed_skills,
            required_skills=required_skills,
            optional_skills=optional_skills,
        )
        match = JobSkillMatch(
            match_percentage=int(computed["match_percentage"]) if computed["has_required_skills"] else None,  # type: ignore[arg-type]
            matched_skills=list(computed["matched_skills"]),  # type: ignore[arg-type]
            missing_skills=list(computed["missing_skills"]),  # type: ignore[arg-type]
            optional_skills=list(computed["optional_skills"]),  # type: ignore[arg-type]
            matched_optional_skills=list(computed["matched_optional_skills"]),  # type: ignore[arg-type]
            has_required_skills=bool(computed["has_required_skills"]),
        )
    has_applied = applicant_meta is not None
    return StudentJobResponse(
        id=str(row["id"]),
        title=str(row.get("title") or ""),
        description=str(row.get("description") or ""),
        company_name=company_name,
        required_skills=required_skills,
        optional_skills=optional_skills,
        employment_type=row.get("employment_type"),
        work_arrangement=row.get("work_arrangement"),
        experience_level=row.get("experience_level"),
        location=row.get("location"),
        working_hours=row.get("working_hours"),
        salary_disclosed=salary_disclosed,
        salary_details=row.get("salary_details") if salary_disclosed else None,
        assessment_required=bool(row.get("assessment_required")),
        assessment_duration_mins=row.get("assessment_duration_mins"),
        assessment_ready=(not bool(row.get("assessment_required"))) or assessment_ready,
        has_applied=has_applied,
        applicant_status=str(applicant_meta.get("status")) if has_applied and applicant_meta.get("status") else None,
        assessment_id=str(applicant_meta.get("assessment_id")) if has_applied and applicant_meta.get("assessment_id") else None,
        assessment_status=str(applicant_meta.get("assessment_status")) if has_applied and applicant_meta.get("assessment_status") else None,
        published_at=row.get("published_at") or row.get("created_at"),
        match=match,
    )


async def _fetch_assessment_attempt_counts(
    db: SupabaseClient, job_ids: List[str]
) -> Dict[str, int]:
    if not job_ids:
        return {}
    try:
        rows = await db.select_many(
            "assessments",
            filters={
                "job_id": f"in.({','.join(job_ids)})",
                "assessment_type": "eq.job_assigned",
            },
            columns="job_id",
        )
    except Exception:
        return {}
    counter = Counter(str(r["job_id"]) for r in rows if r.get("job_id"))
    return dict(counter)


async def _fetch_template_meta(
    db: SupabaseClient, job_ids: List[str]
) -> Dict[str, Dict[str, Any]]:
    if not job_ids:
        return {}
    try:
        tpl_rows = await db.select_many(
            "job_assessment_templates",
            filters={"job_id": f"in.({','.join(job_ids)})"},
            columns="id,job_id,status",
        )
    except Exception:
        return {}
    if not tpl_rows:
        return {}
    tpl_ids = [str(r["id"]) for r in tpl_rows if r.get("id")]
    q_counts: Dict[str, int] = {}
    if tpl_ids:
        try:
            q_rows = await db.select_many(
                "job_assessment_template_questions",
                filters={"template_id": f"in.({','.join(tpl_ids)})"},
                columns="template_id",
            )
            for qr in q_rows:
                tid = str(qr.get("template_id") or "")
                q_counts[tid] = q_counts.get(tid, 0) + 1
        except Exception:
            pass
    return {
        str(r["job_id"]): {
            "id": str(r["id"]),
            "status": str(r.get("status") or "draft"),
            "q_count": q_counts.get(str(r["id"]), 0),
        }
        for r in tpl_rows
    }


async def _ensure_publish_assessment_ready(
    db: SupabaseClient, job_id: str, assessment_required: bool
) -> None:
    if not assessment_required:
        return
    meta_map = await _fetch_template_meta(db, [job_id])
    meta = meta_map.get(job_id)
    if not meta or meta.get("status") not in ("approved", "locked"):
        raise AppError(
            message="Create and approve a 30-MCQ assessment template before publishing this job.",
            status_code=status.HTTP_409_CONFLICT,
            code="ASSESSMENT_NOT_READY",
        )


async def _fetch_applicant_counts(
    db: SupabaseClient, job_ids: List[str]
) -> Dict[str, int]:
    if not job_ids:
        return {}
    in_filter = f"in.({','.join(job_ids)})"
    rows = await db.select_many(
        "applicants",
        filters={"job_id": in_filter},
        columns="job_id",
    )
    counter = Counter(str(r["job_id"]) for r in rows if r.get("job_id"))
    return dict(counter)


async def _get_owned_job_row(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> Dict[str, Any]:
    validated_id = _validate_job_id(job_id)
    row = await db.select_one(
        "jobs",
        filters={"id": f"eq.{validated_id}"},
        columns=JOB_COLUMNS,
    )
    if not row:
        raise AppError(
            message="Job posting not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="JOB_NOT_FOUND",
        )
    if str(row.get("hr_user_id")) != hr_user_id:
        raise AppError(
            message="You do not have permission to access or modify another recruiter's job.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="JOB_OWNERSHIP_REQUIRED",
        )
    return row


async def get_hr_dashboard_stats(db: SupabaseClient, hr_user_id: str) -> Dict[str, int]:
    jobs = await db.select_many(
        "jobs",
        filters={"hr_user_id": f"eq.{hr_user_id}"},
        columns="id,status",
    )
    job_ids = [str(j["id"]) for j in jobs]
    active_jobs = sum(1 for j in jobs if j.get("status") == "open")
    draft_jobs = sum(1 for j in jobs if j.get("status") == "draft")
    closed_jobs = sum(1 for j in jobs if j.get("status") == "closed")

    total_applicants = 0
    assessments_completed = 0
    shortlisted = 0
    if job_ids:
        in_jobs = f"in.({','.join(job_ids)})"
        applicants = await db.select_many(
            "applicants",
            filters={"job_id": in_jobs},
            columns="status",
        )
        total_applicants = len(applicants)
        shortlisted = sum(1 for a in applicants if a.get("status") == "shortlisted")
        try:
            ass_rows = await db.select_many(
                "assessments",
                filters={
                    "job_id": in_jobs,
                    "assessment_type": "eq.job_assigned",
                },
                columns="status",
            )
            assessments_completed = sum(
                1 for ar in ass_rows if ar.get("status") in ("submitted", "evaluated")
            )
        except Exception:
            assessments_completed = sum(
                1 for a in applicants if a.get("status") == "assessment_completed"
            )

    return {
        "active_jobs": active_jobs,
        "draft_jobs": draft_jobs,
        "closed_jobs": closed_jobs,
        "total_applicants": total_applicants,
        "assessments_completed": assessments_completed,
        "shortlisted_candidates": shortlisted,
    }


async def list_hr_jobs(
    db: SupabaseClient, hr_user_id: str, status_filter: Optional[str] = None
) -> JobListResponse:
    all_rows = await db.select_many(
        "jobs",
        filters={"hr_user_id": f"eq.{hr_user_id}"},
        columns=JOB_COLUMNS,
        order="updated_at.desc",
    )

    counts = {
        "all": len(all_rows),
        "published": sum(1 for r in all_rows if r.get("status") == "open"),
        "draft": sum(1 for r in all_rows if r.get("status") == "draft"),
        "closed": sum(1 for r in all_rows if r.get("status") == "closed"),
        "archived": sum(1 for r in all_rows if r.get("status") == "archived"),
    }

    if status_filter and status_filter.strip().lower() != "all":
        target_db_status = _to_db_status(status_filter)
        rows = [r for r in all_rows if r.get("status") == target_db_status]
    else:
        rows = all_rows

    job_ids = [str(r["id"]) for r in rows]
    applicant_counts = await _fetch_applicant_counts(db, job_ids)
    assessment_counts = await _fetch_assessment_attempt_counts(db, job_ids)
    tpl_meta = await _fetch_template_meta(db, job_ids)
    jobs = [
        _serialize_hr_job(
            r,
            applicants_count=applicant_counts.get(str(r["id"]), 0),
            template_meta=tpl_meta.get(str(r["id"])),
            assessments_count=assessment_counts.get(str(r["id"]), 0),
        )
        for r in rows
    ]
    return JobListResponse(jobs=jobs, counts=counts)


async def get_hr_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobResponse:
    row = await _get_owned_job_row(db, job_id, hr_user_id)
    jid = str(row["id"])
    counts = await _fetch_applicant_counts(db, [jid])
    assessment_counts = await _fetch_assessment_attempt_counts(db, [jid])
    tpl_meta = await _fetch_template_meta(db, [jid])
    return _serialize_hr_job(
        row,
        applicants_count=counts.get(jid, 0),
        template_meta=tpl_meta.get(jid),
        assessments_count=assessment_counts.get(jid, 0),
    )


async def create_job(
    db: SupabaseClient, hr_user_id: str, payload: JobCreateRequest
) -> JobResponse:
    db_status = _to_db_status(payload.status)
    # Approved Phase 3 business rule: assessment-required jobs MUST be created
    # as draft first and have a 30-MCQ template approved before publishing.
    if db_status == "open" and payload.assessment_required:
        raise AppError(
            message="Jobs requiring an assessment must be saved as a draft first. Create and approve the 30-MCQ assessment before publishing.",
            status_code=status.HTTP_409_CONFLICT,
            code="ASSESSMENT_NOT_READY",
        )
    now_iso = datetime.now(timezone.utc).isoformat()

    insert_data: Dict[str, Any] = {
        "hr_user_id": hr_user_id,
        "title": payload.title,
        "description": payload.description,
        "required_skills": payload.required_skills,
        "optional_skills": payload.optional_skills,
        "employment_type": payload.employment_type,
        "work_arrangement": payload.work_arrangement,
        "experience_level": payload.experience_level,
        "location": payload.location,
        "working_hours": payload.working_hours,
        "salary_disclosed": payload.salary_disclosed,
        "salary_details": payload.salary_details if payload.salary_disclosed else None,
        "assessment_required": payload.assessment_required,
        "assessment_duration_mins": (
            payload.assessment_duration_mins if payload.assessment_required else None
        ),
        "status": db_status,
        "published_at": now_iso if db_status == "open" else None,
        "closed_at": None,
    }
    created = await db.insert_one("jobs", insert_data)
    return _serialize_hr_job(created, applicants_count=0, template_meta=None)


async def update_job(
    db: SupabaseClient,
    job_id: str,
    hr_user_id: str,
    payload: JobUpdateRequest,
) -> JobResponse:
    existing = await _get_owned_job_row(db, job_id, hr_user_id)
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        counts = await _fetch_applicant_counts(db, [str(existing["id"])])
        return _serialize_hr_job(existing, applicants_count=counts.get(str(existing["id"]), 0))

    # Reconcile cross-field invariants against existing DB values
    if "required_skills" in fields and not fields["required_skills"]:
        raise AppError(
            message="At least one required skill is needed.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="REQUIRED_SKILLS_EMPTY",
        )

    effective_salary_disclosed = (
        fields["salary_disclosed"]
        if "salary_disclosed" in fields
        else bool(existing.get("salary_disclosed"))
    )
    if not effective_salary_disclosed:
        fields["salary_details"] = None

    effective_assessment_required = (
        fields["assessment_required"]
        if "assessment_required" in fields
        else bool(existing.get("assessment_required"))
    )
    effective_duration = (
        fields["assessment_duration_mins"]
        if "assessment_duration_mins" in fields
        else existing.get("assessment_duration_mins")
    )
    if effective_assessment_required:
        if effective_duration is None or not (15 <= int(effective_duration) <= 300):
            raise AppError(
                message="Assessment duration (15–300 minutes) is required when assessment is enabled.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="ASSESSMENT_DURATION_REQUIRED",
            )
    else:
        fields["assessment_duration_mins"] = None

    now_iso = datetime.now(timezone.utc).isoformat()
    if "status" in fields and fields["status"] is not None:
        new_db_status = _to_db_status(fields["status"])
        if new_db_status == "open":
            await _ensure_publish_assessment_ready(
                db, str(existing["id"]), effective_assessment_required
            )
        fields["status"] = new_db_status
        if new_db_status == "open":
            fields["published_at"] = existing.get("published_at") or now_iso
            fields["closed_at"] = None
        elif new_db_status == "closed":
            fields["closed_at"] = now_iso
        elif new_db_status == "draft":
            fields["closed_at"] = None

    rows = await db.update(
        "jobs",
        filters={"id": f"eq.{existing['id']}", "hr_user_id": f"eq.{hr_user_id}"},
        payload=fields,
    )
    updated = rows[0] if rows else {**existing, **fields}
    jid = str(existing["id"])
    counts = await _fetch_applicant_counts(db, [jid])
    tpl_meta = await _fetch_template_meta(db, [jid])
    return _serialize_hr_job(
        updated,
        applicants_count=counts.get(jid, 0),
        template_meta=tpl_meta.get(jid),
    )


async def publish_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobResponse:
    return await update_job(
        db, job_id, hr_user_id, JobUpdateRequest(status="published")
    )


async def close_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobResponse:
    return await update_job(
        db, job_id, hr_user_id, JobUpdateRequest(status="closed")
    )


async def reopen_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobResponse:
    """Reopen a closed or archived job without modifying existing applicants or assessments."""
    existing = await _get_owned_job_row(db, job_id, hr_user_id)
    current_status = str(existing.get("status") or "")
    if current_status not in ("closed", "archived"):
        raise AppError(
            message="Only closed or archived jobs can be reopened.",
            status_code=status.HTTP_409_CONFLICT,
            code="JOB_NOT_CLOSED",
        )
    effective_assessment_required = bool(existing.get("assessment_required"))
    await _ensure_publish_assessment_ready(
        db, str(existing["id"]), effective_assessment_required
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "status": "open",
        # Preserve original published_at and all applicant/assessment history.
        "published_at": existing.get("published_at") or now_iso,
        "closed_at": None,
    }
    rows = await db.update(
        "jobs",
        filters={"id": f"eq.{existing['id']}", "hr_user_id": f"eq.{hr_user_id}"},
        payload=payload,
    )
    updated = rows[0] if rows else {**existing, **payload}
    jid = str(existing["id"])
    counts = await _fetch_applicant_counts(db, [jid])
    assessment_counts = await _fetch_assessment_attempt_counts(db, [jid])
    tpl_meta = await _fetch_template_meta(db, [jid])
    return _serialize_hr_job(
        updated,
        applicants_count=counts.get(jid, 0),
        template_meta=tpl_meta.get(jid),
        assessments_count=assessment_counts.get(jid, 0),
    )


async def archive_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobResponse:
    """Archive a job safely while preserving all applicant and assessment records."""
    existing = await _get_owned_job_row(db, job_id, hr_user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "status": "archived",
        "closed_at": existing.get("closed_at") or now_iso,
    }
    rows = await db.update(
        "jobs",
        filters={"id": f"eq.{existing['id']}", "hr_user_id": f"eq.{hr_user_id}"},
        payload=payload,
    )
    updated = rows[0] if rows else {**existing, **payload}
    jid = str(existing["id"])
    counts = await _fetch_applicant_counts(db, [jid])
    assessment_counts = await _fetch_assessment_attempt_counts(db, [jid])
    tpl_meta = await _fetch_template_meta(db, [jid])
    return _serialize_hr_job(
        updated,
        applicants_count=counts.get(jid, 0),
        template_meta=tpl_meta.get(jid),
        assessments_count=assessment_counts.get(jid, 0),
    )


async def delete_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> Dict[str, Any]:
    """Permanently delete a job ONLY when it has no applicants, attempts, or locked template.

    Never bypasses database deletion-protection triggers. For unused templates
    (zero applicants and zero attempts):
    1. If the template is `approved`, safely demote it to `draft` first.
    2. Delete its questions while the parent template still exists in `draft`
       status (avoiding PostgreSQL ON DELETE CASCADE firing the question DELETE
       trigger after the parent template row has already been removed, which
       sees NULL status and raises TEMPLATE_APPROVED_REQUIRES_DRAFT).
    3. Delete the empty `draft` template row, then delete the job row.
    """
    existing = await _get_owned_job_row(db, job_id, hr_user_id)
    jid = str(existing["id"])

    # Fail-closed direct reads (never swallow DB errors during delete checks)
    applicant_rows = await db.select_many(
        "applicants",
        filters={"job_id": f"eq.{jid}"},
        columns="id",
    )
    assessment_rows = await db.select_many(
        "assessments",
        filters={"job_id": f"eq.{jid}", "assessment_type": "eq.job_assigned"},
        columns="id",
    )
    tpl_row = await db.select_one(
        "job_assessment_templates",
        filters={"job_id": f"eq.{jid}"},
        columns="id,hr_user_id,status,approved_at,approved_by",
    )
    tpl_status = str(tpl_row.get("status")) if tpl_row and tpl_row.get("status") else "none"

    can_delete, reason = _compute_delete_eligibility(
        applicants_count=len(applicant_rows),
        assessments_count=len(assessment_rows),
        tpl_status=tpl_status,
    )
    if not can_delete:
        code = (
            "JOB_HAS_LOCKED_ASSESSMENT"
            if tpl_status == "locked"
            else "JOB_HAS_ASSESSMENT_ATTEMPTS"
            if len(assessment_rows) > 0
            else "JOB_HAS_APPLICANTS"
        )
        raise AppError(
            message=reason or "This job cannot be deleted safely. Archive it instead.",
            status_code=status.HTTP_409_CONFLICT,
            code=code,
            details={"can_archive": True},
        )

    trigger_messages = {
        "JOB_HAS_LOCKED_ASSESSMENT": (
            "JOB_HAS_LOCKED_ASSESSMENT",
            "This job has a locked assessment template because candidates have started the assessment. Archive it instead.",
        ),
        "JOB_HAS_ASSESSMENT_ATTEMPTS": (
            "JOB_HAS_ASSESSMENT_ATTEMPTS",
            "This job has candidate assessment attempts on record. Archive it instead.",
        ),
        "TEMPLATE_LOCKED": (
            "JOB_HAS_LOCKED_ASSESSMENT",
            "This job's assessment template is locked and cannot be deleted. Archive the job instead.",
        ),
        "TEMPLATE_LOCKED_CANNOT_DELETE": (
            "JOB_HAS_LOCKED_ASSESSMENT",
            "This job's assessment template is locked and cannot be deleted. Archive the job instead.",
        ),
        "TEMPLATE_APPROVED_REQUIRES_DRAFT": (
            "TEMPLATE_APPROVED_REQUIRES_DRAFT",
            "This job's approved assessment template prevented deletion. Archive the job or move the template to draft first.",
        ),
    }

    def _map_trigger_error(exc: AppError) -> None:
        rpc_code = getattr(exc, "rpc_code", None)
        if rpc_code in trigger_messages:
            err_code, err_msg = trigger_messages[rpc_code]
            raise AppError(
                message=err_msg,
                status_code=status.HTTP_409_CONFLICT,
                code=err_code,
                details={"can_archive": True},
            ) from exc

    demoted_tpl_snapshot: Optional[Dict[str, Any]] = None
    tpl_id: Optional[str] = str(tpl_row["id"]) if tpl_row and tpl_row.get("id") else None

    if tpl_row and tpl_id:
        if tpl_status == "approved":
            updated_rows = await db.update(
                "job_assessment_templates",
                filters={
                    "id": f"eq.{tpl_id}",
                    "hr_user_id": f"eq.{hr_user_id}",
                    "status": "eq.approved",
                },
                payload={"status": "draft", "approved_at": None, "approved_by": None},
            )
            if not updated_rows:
                latest_tpl = await db.select_one(
                    "job_assessment_templates",
                    filters={"id": f"eq.{tpl_id}"},
                    columns="status",
                )
                latest_status = str(latest_tpl.get("status")) if latest_tpl else "none"
                if latest_status == "locked":
                    raise AppError(
                        message=trigger_messages["JOB_HAS_LOCKED_ASSESSMENT"][1],
                        status_code=status.HTTP_409_CONFLICT,
                        code="JOB_HAS_LOCKED_ASSESSMENT",
                        details={"can_archive": True},
                    )
                if latest_status != "draft":
                    raise AppError(
                        message="Assessment template status changed concurrently. Please refresh and try again.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="TEMPLATE_STATE_CONFLICT",
                        details={"can_archive": True},
                    )
            else:
                demoted_tpl_snapshot = tpl_row

            # Re-verify zero applicants/attempts right after moving approved -> draft
            # (now apply_for_job cannot create new assessment-required applications).
            post_apps = await db.select_many(
                "applicants", filters={"job_id": f"eq.{jid}"}, columns="id"
            )
            post_ass = await db.select_many(
                "assessments",
                filters={"job_id": f"eq.{jid}", "assessment_type": "eq.job_assigned"},
                columns="id",
            )
            if post_apps or post_ass:
                if demoted_tpl_snapshot is not None:
                    try:
                        await db.update(
                            "job_assessment_templates",
                            filters={
                                "id": f"eq.{tpl_id}",
                                "hr_user_id": f"eq.{hr_user_id}",
                                "status": "eq.draft",
                            },
                            payload={
                                "status": "approved",
                                "approved_at": demoted_tpl_snapshot.get("approved_at"),
                                "approved_by": demoted_tpl_snapshot.get("approved_by"),
                            },
                        )
                    except Exception:
                        pass
                raise AppError(
                    message=(
                        "A candidate applied or started an assessment while deletion was in progress. "
                        "Archive this job instead to preserve history."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                    code="JOB_HAS_ASSESSMENT_ATTEMPTS" if post_ass else "JOB_HAS_APPLICANTS",
                    details={"can_archive": True},
                )

        # Delete child questions while parent template still exists in 'draft' status
        # so trg_prevent_locked_template_q_mutation sees status = 'draft' (not NULL).
        try:
            await db.delete(
                "job_assessment_template_questions",
                filters={"template_id": f"eq.{tpl_id}"},
            )
            await db.delete(
                "job_assessment_templates",
                filters={
                    "id": f"eq.{tpl_id}",
                    "hr_user_id": f"eq.{hr_user_id}",
                    "status": "eq.draft",
                },
            )
        except AppError as exc:
            _map_trigger_error(exc)
            raise

    try:
        await db.delete(
            "jobs",
            filters={"id": f"eq.{jid}", "hr_user_id": f"eq.{hr_user_id}"},
        )
    except AppError as exc:
        _map_trigger_error(exc)
        raise

    return {"deleted": True, "job_id": jid, "message": "Job posting deleted permanently."}


async def _fetch_student_applicant_map(
    db: SupabaseClient, job_ids: List[str], student_user_id: Optional[str]
) -> Dict[str, Dict[str, Any]]:
    if not student_user_id or not job_ids:
        return {}
    try:
        app_rows = await db.select_many(
            "applicants",
            filters={
                "student_user_id": f"eq.{student_user_id}",
                "job_id": f"in.({','.join(job_ids)})",
            },
            columns="job_id,status,assessment_id",
        )
    except Exception:
        return {}
    if not app_rows:
        return {}
    aid_list = sorted({str(r["assessment_id"]) for r in app_rows if r.get("assessment_id")})
    a_status_map: Dict[str, str] = {}
    if aid_list:
        try:
            a_rows = await db.select_many(
                "assessments",
                filters={"id": f"in.({','.join(aid_list)})"},
                columns="id,status",
            )
            a_status_map = {str(ar["id"]): str(ar.get("status") or "") for ar in a_rows}
        except Exception:
            pass
    legacy_map = {
        "assessment_invited": "applied",
        "assessment_completed": "applied",
        "interview_invited": "interview_scheduled",
        "screening": "under_review",
    }
    out: Dict[str, Dict[str, Any]] = {}
    for r in app_rows:
        aid = str(r["assessment_id"]) if r.get("assessment_id") else None
        raw_st = str(r.get("status") or "applied")
        out[str(r["job_id"])] = {
            "status": legacy_map.get(raw_st, raw_st),
            "assessment_id": aid,
            "assessment_status": a_status_map.get(aid) if aid else None,
        }
    return out


async def list_published_jobs_for_students(
    db: SupabaseClient,
    student_user_id: Optional[str] = None,
) -> StudentJobListResponse:
    rows = await db.select_many(
        "jobs",
        filters={"status": "eq.open"},
        columns=JOB_COLUMNS,
        order="published_at.desc.nullslast,created_at.desc",
    )
    confirmed_skills: List[str] = []
    if student_user_id:
        confirmed_skills = await get_confirmed_skill_names(db, student_user_id)

    hr_ids = sorted({str(r["hr_user_id"]) for r in rows if r.get("hr_user_id")})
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

    job_ids = [str(r["id"]) for r in rows]
    tpl_meta = await _fetch_template_meta(db, job_ids)
    app_map = await _fetch_student_applicant_map(db, job_ids, student_user_id)

    jobs = [
        _serialize_student_job(
            r,
            company_name=company_map.get(str(r.get("hr_user_id"))),
            confirmed_skills=confirmed_skills if confirmed_skills else None,
            assessment_ready=(
                (not bool(r.get("assessment_required")))
                or (
                    str(r["id"]) in tpl_meta
                    and tpl_meta[str(r["id"])].get("status") in ("approved", "locked")
                )
            ),
            applicant_meta=app_map.get(str(r["id"])),
        )
        for r in rows
    ]
    return StudentJobListResponse(
        jobs=jobs,
        has_confirmed_skills=len(confirmed_skills) > 0,
    )


async def get_published_job_for_student(
    db: SupabaseClient,
    job_id: str,
    student_user_id: Optional[str] = None,
) -> StudentJobResponse:
    validated_id = _validate_job_id(job_id)
    row = await db.select_one(
        "jobs",
        filters={"id": f"eq.{validated_id}", "status": "eq.open"},
        columns=JOB_COLUMNS,
    )
    if not row:
        raise AppError(
            message="Job posting not found or no longer open.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="JOB_NOT_FOUND",
        )
    confirmed_skills: List[str] = []
    if student_user_id:
        confirmed_skills = await get_confirmed_skill_names(db, student_user_id)

    company_name: Optional[str] = None
    if row.get("hr_user_id"):
        hr_prof = await db.select_one(
            "hr_profiles",
            filters={"user_id": f"eq.{row['hr_user_id']}"},
            columns="company_name",
        )
        if hr_prof and (hr_prof.get("company_name") or "").strip():
            company_name = hr_prof["company_name"].strip()

    tpl_meta = await _fetch_template_meta(db, [validated_id])
    app_map = await _fetch_student_applicant_map(db, [validated_id], student_user_id)
    ready = (not bool(row.get("assessment_required"))) or (
        validated_id in tpl_meta
        and tpl_meta[validated_id].get("status") in ("approved", "locked")
    )
    return _serialize_student_job(
        row,
        company_name=company_name,
        confirmed_skills=confirmed_skills if confirmed_skills else None,
        assessment_ready=ready,
        applicant_meta=app_map.get(validated_id),
    )
