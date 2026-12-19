"""Business logic for CV skill extraction, student review/confirmation, and persistence."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import status

from app.core.errors import AppError
from app.db.supabase import SupabaseClient
from app.schemas.skills import (
    CVAnalyzeResponse,
    CVExtractionRecord,
    GeminiCVAnalysis,
    StudentSkillItem,
    StudentSkillsResponse,
    StudentSkillUpsertItem,
)
from app.services.cv_extractor import extract_cv_text
from app.services.gemini_cv_service import analyze_cv_text_with_gemini
from app.services.skill_normalizer import (
    CANONICAL_CATEGORIES,
    normalize_category,
    normalize_skill,
)
from app.services.storage_service import SupabaseStorageService, assert_owner_path

logger = logging.getLogger(__name__)

_SKILL_COLUMNS = (
    "id,student_user_id,name,normalized_key,category,source,evidence,"
    "is_confirmed,confirmed_at,created_at,updated_at"
)
_EXTRACTION_COLUMNS = (
    "id,student_user_id,cv_storage_path,cv_filename,status,error_code,"
    "error_message,model_used,extracted_payload,raw_char_count,extracted_at"
)


def _serialize_skill(row: Dict[str, Any]) -> StudentSkillItem:
    return StudentSkillItem(
        id=str(row["id"]),
        name=str(row.get("name") or ""),
        normalized_key=str(row.get("normalized_key") or ""),
        category=str(row.get("category") or "Tools & Technologies"),
        source=str(row.get("source") or "cv_extracted"),  # type: ignore[arg-type]
        evidence=row.get("evidence"),
        is_confirmed=bool(row.get("is_confirmed")),
        confirmed_at=row.get("confirmed_at"),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
    )


def _serialize_extraction(row: Dict[str, Any]) -> CVExtractionRecord:
    raw_payload = row.get("extracted_payload") or {}
    try:
        analysis = GeminiCVAnalysis.model_validate(raw_payload)
    except Exception:
        analysis = GeminiCVAnalysis()

    return CVExtractionRecord(
        id=str(row["id"]),
        cv_storage_path=str(row.get("cv_storage_path") or ""),
        cv_filename=row.get("cv_filename"),
        status="succeeded" if row.get("status") == "succeeded" else "failed",
        error_code=row.get("error_code"),
        error_message=row.get("error_message"),
        model_used=row.get("model_used"),
        extracted_payload=analysis,
        raw_char_count=int(row.get("raw_char_count") or 0),
        extracted_at=row.get("extracted_at"),
    )


async def get_latest_extraction(
    db: SupabaseClient, student_user_id: str
) -> Optional[CVExtractionRecord]:
    rows = await db.select_many(
        "cv_extractions",
        filters={"student_user_id": f"eq.{student_user_id}"},
        columns=_EXTRACTION_COLUMNS,
        order="extracted_at.desc",
    )
    return _serialize_extraction(rows[0]) if rows else None


async def get_student_skills_rows(
    db: SupabaseClient, student_user_id: str
) -> List[Dict[str, Any]]:
    return await db.select_many(
        "student_skills",
        filters={"student_user_id": f"eq.{student_user_id}"},
        columns=_SKILL_COLUMNS,
        order="category.asc,name.asc",
    )


async def get_confirmed_skill_names(
    db: SupabaseClient, student_user_id: str
) -> List[str]:
    rows = await db.select_many(
        "student_skills",
        filters={
            "student_user_id": f"eq.{student_user_id}",
            "is_confirmed": "eq.true",
        },
        columns="name",
    )
    return [str(r["name"]) for r in rows if r.get("name")]


async def get_student_skills(
    db: SupabaseClient, student_user_id: str
) -> StudentSkillsResponse:
    rows = await get_student_skills_rows(db, student_user_id)
    items = [_serialize_skill(r) for r in rows]
    confirmed = [s for s in items if s.is_confirmed]
    unconfirmed = [s for s in items if not s.is_confirmed]
    latest = await get_latest_extraction(db, student_user_id)

    return StudentSkillsResponse(
        categories=list(CANONICAL_CATEGORIES),
        skills=items,
        confirmed_skills=confirmed,
        unconfirmed_skills=unconfirmed,
        has_confirmed_skills=len(confirmed) > 0,
        latest_extraction=latest,
    )


async def _record_failed_extraction(
    db: SupabaseClient,
    *,
    student_user_id: str,
    storage_path: str,
    filename: str,
    error_code: str,
    error_message: str,
    raw_char_count: int = 0,
) -> None:
    try:
        await db.insert_one(
            "cv_extractions",
            {
                "student_user_id": student_user_id,
                "cv_storage_path": storage_path,
                "cv_filename": filename,
                "status": "failed",
                "error_code": error_code,
                "error_message": error_message[:500],
                "extracted_payload": {},
                "raw_char_count": raw_char_count,
                "extracted_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception as exc:
        logger.warning("Could not record failed CV extraction: %s", type(exc).__name__)


async def analyze_student_cv(
    db: SupabaseClient,
    storage: SupabaseStorageService,
    student_user_id: str,
) -> CVAnalyzeResponse:
    """Securely download student's private CV, extract text, analyze via Gemini,
    and save UNCONFIRMED skill candidates for student review.
    """
    profile_row = await db.select_one(
        "student_profiles",
        filters={"user_id": f"eq.{student_user_id}"},
        columns="user_id,cv_storage_path,cv_filename",
    )
    storage_path = profile_row.get("cv_storage_path") if profile_row else None
    filename = (profile_row.get("cv_filename") if profile_row else None) or "cv.pdf"
    if not storage_path:
        raise AppError(
            message="Please upload a CV before running skill extraction.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="CV_NOT_FOUND",
        )

    assert_owner_path(storage_path, student_user_id)
    file_bytes = await storage.download_object(storage_path)

    raw_char_count = 0
    try:
        cv_text, raw_char_count = await asyncio.to_thread(
            extract_cv_text, filename, file_bytes
        )
    except AppError as exc:
        await _record_failed_extraction(
            db,
            student_user_id=student_user_id,
            storage_path=storage_path,
            filename=filename,
            error_code=exc.code,
            error_message=exc.message,
        )
        raise

    try:
        analysis, model_used = await asyncio.to_thread(
            analyze_cv_text_with_gemini, cv_text
        )
    except AppError as exc:
        await _record_failed_extraction(
            db,
            student_user_id=student_user_id,
            storage_path=storage_path,
            filename=filename,
            error_code=exc.code,
            error_message=exc.message,
            raw_char_count=raw_char_count,
        )
        raise

    now_iso = datetime.now(timezone.utc).isoformat()
    extraction_row = await db.insert_one(
        "cv_extractions",
        {
            "student_user_id": student_user_id,
            "cv_storage_path": storage_path,
            "cv_filename": filename,
            "status": "succeeded",
            "model_used": model_used,
            "extracted_payload": analysis.model_dump(),
            "raw_char_count": raw_char_count,
            "extracted_at": now_iso,
        },
    )

    # Insert new AI-extracted skills as UNCONFIRMED without overwriting existing
    # student-confirmed or manually-added skills.
    existing_rows = await get_student_skills_rows(db, student_user_id)
    existing_by_key = {str(r["normalized_key"]): r for r in existing_rows}

    for skill in analysis.skills:
        key, display_name = normalize_skill(skill.name)
        if not key:
            continue
        existing = existing_by_key.get(key)
        if existing and (existing.get("is_confirmed") or existing.get("source") == "manually_added"):
            continue
        await db.upsert_one(
            "student_skills",
            {
                "student_user_id": student_user_id,
                "name": display_name[:80],
                "normalized_key": key,
                "category": normalize_category(skill.category),
                "source": "cv_extracted",
                "evidence": (skill.evidence or "").strip()[:300] or None,
                "is_confirmed": False,
                "confirmed_at": None,
            },
            on_conflict="student_user_id,normalized_key",
        )

    final_rows = await get_student_skills_rows(db, student_user_id)
    return CVAnalyzeResponse(
        extraction=_serialize_extraction(extraction_row),
        skills=[_serialize_skill(r) for r in final_rows],
        message=(
            f"Extracted {len(analysis.skills)} skill(s) from your CV. "
            "Please review and confirm them before they are used for job matching."
        ),
    )


async def confirm_student_skills(
    db: SupabaseClient,
    student_user_id: str,
    submitted_skills: List[StudentSkillUpsertItem],
) -> StudentSkillsResponse:
    """Persist the student's reviewed, edited, added, and explicitly confirmed skill set.

    Any existing skills omitted from `submitted_skills` are deleted for this student.
    All submitted skills are normalized, deduplicated, and marked `is_confirmed=True`.
    """
    existing_rows = await get_student_skills_rows(db, student_user_id)
    existing_by_key = {str(r["normalized_key"]): r for r in existing_rows}

    deduped: Dict[str, Dict[str, Any]] = {}
    now_iso = datetime.now(timezone.utc).isoformat()

    for item in submitted_skills:
        key, display_name = normalize_skill(item.name)
        if not key:
            continue
        if key in deduped:
            continue
        prev = existing_by_key.get(key)
        # Preserve original provenance when known (cv_extracted vs manually_added)
        if prev and prev.get("source") in ("cv_extracted", "manually_added"):
            source = prev["source"]
        elif item.source in ("cv_extracted", "manually_added"):
            source = item.source
        else:
            source = "student_confirmed"

        evidence = (item.evidence or (prev.get("evidence") if prev else None) or None)
        if evidence:
            evidence = evidence.strip()[:300] or None

        deduped[key] = {
            "student_user_id": student_user_id,
            "name": display_name[:80],
            "normalized_key": key,
            "category": normalize_category(item.category),
            "source": source,
            "evidence": evidence,
            "is_confirmed": True,
            "confirmed_at": now_iso,
        }

    # Remove skills deleted by the student during review
    removed_keys = [k for k in existing_by_key.keys() if k not in deduped]
    if removed_keys:
        # Delete per key safely (avoids URL quoting issues with characters like C++, C#)
        for rkey in removed_keys:
            row_id = existing_by_key[rkey]["id"]
            await db.delete(
                "student_skills",
                filters={
                    "id": f"eq.{row_id}",
                    "student_user_id": f"eq.{student_user_id}",
                },
            )

    for payload in deduped.values():
        await db.upsert_one(
            "student_skills",
            payload,
            on_conflict="student_user_id,normalized_key",
        )

    return await get_student_skills(db, student_user_id)
