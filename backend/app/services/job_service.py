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
    "location,employment_type,work_arrangement,working_hours,"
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


def _serialize_hr_job(row: Dict[str, Any], applicants_count: int = 0) -> JobResponse:
    db_status = str(row.get("status") or "draft")
    salary_disclosed = bool(row.get("salary_disclosed"))
    return JobResponse(
        id=str(row["id"]),
        hr_user_id=str(row["hr_user_id"]),
        title=str(row.get("title") or ""),
        description=str(row.get("description") or ""),
        required_skills=list(row.get("required_skills") or []),
        optional_skills=list(row.get("optional_skills") or []),
        employment_type=row.get("employment_type"),
        work_arrangement=row.get("work_arrangement"),
        location=row.get("location"),
        working_hours=row.get("working_hours"),
        salary_disclosed=salary_disclosed,
        salary_details=row.get("salary_details") if salary_disclosed else None,
        assessment_required=bool(row.get("assessment_required")),
        assessment_duration_mins=row.get("assessment_duration_mins"),
        status=_DB_TO_API_STATUS.get(db_status, "draft"),  # type: ignore[arg-type]
        applicants_count=applicants_count,
        published_at=row.get("published_at"),
        closed_at=row.get("closed_at"),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
    )


def _serialize_student_job(
    row: Dict[str, Any],
    company_name: Optional[str] = None,
    confirmed_skills: Optional[List[str]] = None,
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
    return StudentJobResponse(
        id=str(row["id"]),
        title=str(row.get("title") or ""),
        description=str(row.get("description") or ""),
        company_name=company_name,
        required_skills=required_skills,
        optional_skills=optional_skills,
        employment_type=row.get("employment_type"),
        work_arrangement=row.get("work_arrangement"),
        location=row.get("location"),
        working_hours=row.get("working_hours"),
        salary_disclosed=salary_disclosed,
        salary_details=row.get("salary_details") if salary_disclosed else None,
        assessment_required=bool(row.get("assessment_required")),
        assessment_duration_mins=row.get("assessment_duration_mins"),
        published_at=row.get("published_at") or row.get("created_at"),
        match=match,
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
        applicants = await db.select_many(
            "applicants",
            filters={"job_id": f"in.({','.join(job_ids)})"},
            columns="status",
        )
        total_applicants = len(applicants)
        assessments_completed = sum(
            1 for a in applicants if a.get("status") == "assessment_completed"
        )
        shortlisted = sum(1 for a in applicants if a.get("status") == "shortlisted")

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
    }

    if status_filter and status_filter.strip().lower() != "all":
        target_db_status = _to_db_status(status_filter)
        rows = [r for r in all_rows if r.get("status") == target_db_status]
    else:
        rows = all_rows

    applicant_counts = await _fetch_applicant_counts(
        db, [str(r["id"]) for r in rows]
    )
    jobs = [
        _serialize_hr_job(r, applicants_count=applicant_counts.get(str(r["id"]), 0))
        for r in rows
    ]
    return JobListResponse(jobs=jobs, counts=counts)


async def get_hr_job(
    db: SupabaseClient, job_id: str, hr_user_id: str
) -> JobResponse:
    row = await _get_owned_job_row(db, job_id, hr_user_id)
    counts = await _fetch_applicant_counts(db, [str(row["id"])])
    return _serialize_hr_job(row, applicants_count=counts.get(str(row["id"]), 0))


async def create_job(
    db: SupabaseClient, hr_user_id: str, payload: JobCreateRequest
) -> JobResponse:
    db_status = _to_db_status(payload.status)
    now_iso = datetime.now(timezone.utc).isoformat()

    insert_data: Dict[str, Any] = {
        "hr_user_id": hr_user_id,
        "title": payload.title,
        "description": payload.description,
        "required_skills": payload.required_skills,
        "optional_skills": payload.optional_skills,
        "employment_type": payload.employment_type,
        "work_arrangement": payload.work_arrangement,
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
    return _serialize_hr_job(created, applicants_count=0)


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
    counts = await _fetch_applicant_counts(db, [str(existing["id"])])
    return _serialize_hr_job(updated, applicants_count=counts.get(str(existing["id"]), 0))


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

    jobs = [
        _serialize_student_job(
            r,
            company_name=company_map.get(str(r.get("hr_user_id"))),
            confirmed_skills=confirmed_skills if confirmed_skills else None,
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
    return _serialize_student_job(
        row,
        company_name=company_name,
        confirmed_skills=confirmed_skills if confirmed_skills else None,
    )
