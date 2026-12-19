"""Unit tests for CV text extraction, Gemini mocked parsing, skill confirmation,
and deterministic Job Skill Matching Engine.

All automated tests here mock Gemini API calls to avoid API costs.
"""

import io
import json
import sys
import uuid
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.errors import AppError
from app.db.supabase import get_supabase_client
from app.main import app
from app.schemas.auth import UserProfile
from app.schemas.skills import GeminiCVAnalysis, GeminiExtractedSkill
from app.services.cv_extractor import extract_cv_text, minimize_pii
from app.services.skill_normalizer import (
    match_student_skills_to_job,
    normalize_skill,
)
from app.services.storage_service import get_storage_service


class FakeSkillsSupabase:
    """In-memory fake for student_profiles, cv_extractions, student_skills, jobs, hr_profiles."""

    def __init__(self) -> None:
        self.student_profiles: Dict[str, Dict[str, Any]] = {}
        self.cv_extractions: List[Dict[str, Any]] = []
        self.student_skills: Dict[str, Dict[str, Any]] = {}  # id -> row
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.hr_profiles: Dict[str, Dict[str, Any]] = {
            "hr-1": {"user_id": "hr-1", "company_name": "Acme Labs"}
        }

    def _matches(self, row: Dict[str, Any], filters: Optional[Dict[str, str]]) -> bool:
        if not filters:
            return True
        for col, expr in filters.items():
            val = row.get(col)
            if expr.startswith("eq."):
                target = expr[3:]
                if target == "true":
                    if val is not True:
                        return False
                elif target == "false":
                    if val is not False:
                        return False
                elif str(val) != target:
                    return False
            elif expr.startswith("in.(") and expr.endswith(")"):
                allowed = {x.strip() for x in expr[4:-1].split(",") if x.strip()}
                if str(val) not in allowed:
                    return False
        return True

    def _table(self, table: str) -> List[Dict[str, Any]]:
        if table == "student_profiles":
            return list(self.student_profiles.values())
        if table == "cv_extractions":
            return list(self.cv_extractions)
        if table == "student_skills":
            return list(self.student_skills.values())
        if table == "jobs":
            return list(self.jobs.values())
        if table == "hr_profiles":
            return list(self.hr_profiles.values())
        return []

    async def select_one(
        self, table: str, filters: Dict[str, str], columns: str = "*"
    ) -> Optional[Dict[str, Any]]:
        rows = await self.select_many(table, filters=filters, columns=columns)
        return rows[0] if rows else None

    async def select_many(
        self,
        table: str,
        filters: Optional[Dict[str, str]] = None,
        columns: str = "*",
        order: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        rows = [dict(r) for r in self._table(table) if self._matches(r, filters)]
        if table == "cv_extractions" and order and "desc" in order:
            rows.sort(key=lambda r: r.get("extracted_at") or "", reverse=True)
        return rows

    async def insert_one(self, table: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        row = {"id": str(uuid.uuid4()), "created_at": now, **payload}
        if table == "cv_extractions":
            self.cv_extractions.append(row)
        elif table == "jobs":
            self.jobs[row["id"]] = row
        elif table == "student_skills":
            self.student_skills[row["id"]] = row
        return dict(row)

    async def upsert_one(
        self, table: str, payload: Dict[str, Any], on_conflict: str
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        if table == "student_profiles":
            uid = payload["user_id"]
            merged = {**self.student_profiles.get(uid, {}), **payload}
            self.student_profiles[uid] = merged
            return dict(merged)
        if table == "student_skills":
            for sid, existing in self.student_skills.items():
                if (
                    existing.get("student_user_id") == payload.get("student_user_id")
                    and existing.get("normalized_key") == payload.get("normalized_key")
                ):
                    existing.update(payload)
                    existing["updated_at"] = now
                    return dict(existing)
            row = {
                "id": str(uuid.uuid4()),
                "created_at": now,
                "updated_at": now,
                **payload,
            }
            self.student_skills[row["id"]] = row
            return dict(row)
        return payload

    async def update(
        self, table: str, filters: Dict[str, str], payload: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        return []

    async def delete(
        self, table: str, filters: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        removed = []
        if table == "student_skills":
            for sid in list(self.student_skills.keys()):
                if self._matches(self.student_skills[sid], filters):
                    removed.append(self.student_skills.pop(sid))
        return removed


class FakeCVStorage:
    def __init__(self, files: Dict[str, bytes]) -> None:
        self.files = files

    async def download_object(self, storage_path: str) -> bytes:
        if storage_path not in self.files:
            raise AppError("CV file not found", 404, "CV_FILE_NOT_FOUND")
        return self.files[storage_path]


class SkillExtractionAndMatchingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.db = FakeSkillsSupabase()
        self.alice = UserProfile(
            id="stu-alice", email="alice@uni.edu", role="student", full_name="Alice"
        )
        self.bob = UserProfile(
            id="stu-bob", email="bob@uni.edu", role="student", full_name="Bob"
        )
        self.hr = UserProfile(
            id="hr-1", email="hr@acme.com", role="hr", full_name="HR"
        )
        app.dependency_overrides.clear()
        app.dependency_overrides[get_supabase_client] = lambda: self.db

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_skill_alias_normalization_and_matching_formula(self) -> None:
        self.assertEqual(normalize_skill("Postgres"), ("postgresql", "PostgreSQL"))
        self.assertEqual(normalize_skill("JS"), ("javascript", "JavaScript"))
        self.assertEqual(normalize_skill("Py"), ("python", "Python"))
        self.assertEqual(normalize_skill("ReactJS"), ("react", "React"))

        # Exact prompt example: 4/5 = 80%, optional skills don't affect %
        res = match_student_skills_to_job(
            confirmed_skills=["py", "reactjs", "FastAPI", "postgres", "AWS", "python"],
            required_skills=["Python", "React", "FastAPI", "PostgreSQL", "Docker", "python"],
            optional_skills=["AWS", "Kubernetes"],
        )
        self.assertEqual(res["match_percentage"], 80)
        self.assertEqual(
            res["matched_skills"], ["Python", "React", "FastAPI", "PostgreSQL"]
        )
        self.assertEqual(res["missing_skills"], ["Docker"])
        self.assertEqual(res["optional_skills"], ["AWS", "Kubernetes"])
        self.assertEqual(res["matched_optional_skills"], ["AWS"])

        # Zero required skills does not divide by zero
        empty_res = match_student_skills_to_job(["Python"], [], ["Docker"])
        self.assertEqual(empty_res["match_percentage"], 0)
        self.assertFalse(empty_res["has_required_skills"])

    def test_pii_minimization_and_unsupported_formats(self) -> None:
        redacted = minimize_pii(
            "Jane Doe\nEmail: jane.doe@example.com\nPhone: +92 300 1234567\nSkills: Python, SQL"
        )
        self.assertNotIn("jane.doe@example.com", redacted)
        self.assertNotIn("1234567", redacted)
        self.assertIn("[EMAIL]", redacted)
        self.assertIn("[PHONE]", redacted)

        with self.assertRaises(AppError) as ctx_doc:
            extract_cv_text("legacy.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1fake")
        self.assertEqual(ctx_doc.exception.code, "UNSUPPORTED_DOC_FORMAT")

        with self.assertRaises(AppError) as ctx_empty:
            extract_cv_text("empty.pdf", b"")
        self.assertEqual(ctx_empty.exception.code, "EMPTY_DOCUMENT")

    def test_full_mocked_extract_review_confirm_match_and_isolation(self) -> None:
        cv_path = "users/stu-alice/documents/uuid-alice.pdf"
        self.db.student_profiles["stu-alice"] = {
            "user_id": "stu-alice",
            "cv_storage_path": cv_path,
            "cv_filename": "alice-cv.pdf",
            "cv_uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        job_id = str(uuid.uuid4())
        self.db.jobs[job_id] = {
            "id": job_id,
            "hr_user_id": "hr-1",
            "title": "Full-Stack Developer",
            "description": "Build web apps.",
            "required_skills": ["Python", "React", "FastAPI", "PostgreSQL", "Docker"],
            "optional_skills": ["AWS"],
            "employment_type": "Full-time",
            "work_arrangement": "Remote",
            "status": "open",
            "published_at": datetime.now(timezone.utc).isoformat(),
        }

        storage = FakeCVStorage({cv_path: b"%PDF-1.7 fake"})
        app.dependency_overrides[get_storage_service] = lambda: storage
        app.dependency_overrides[get_current_user] = lambda: self.alice

        mock_analysis = GeminiCVAnalysis(
            skills=[
                GeminiExtractedSkill(name="py", category="Programming Language", evidence="Built APIs"),
                GeminiExtractedSkill(name="ReactJS", category="Frontend", evidence="Built UI"),
                GeminiExtractedSkill(name="postgres", category="Database", evidence="Stored data"),
                GeminiExtractedSkill(name="FastAPI", category="Backend", evidence="REST backend"),
            ],
            education=[],
            projects=[],
            certifications=[],
            experience=[],
        )

        # 1. Analyze CV -> saves UNCONFIRMED skills (must NOT match jobs yet!)
        with (
            patch(
                "app.services.student_skills_service.extract_cv_text",
                return_value=("Skills: Python, React, PostgreSQL, FastAPI", 42),
            ),
            patch(
                "app.services.student_skills_service.analyze_cv_text_with_gemini",
                return_value=(mock_analysis, "gemini-3.6-flash"),
            ),
        ):
            r_analyze = self.client.post("/api/v1/student/cv/analyze")

        self.assertEqual(r_analyze.status_code, 200)
        body = r_analyze.json()
        self.assertEqual(body["extraction"]["status"], "succeeded")
        self.assertEqual(len(body["skills"]), 4)
        self.assertTrue(all(s["is_confirmed"] is False for s in body["skills"]))
        # Normalized aliases
        names = {s["name"] for s in body["skills"]}
        self.assertEqual(names, {"Python", "React", "PostgreSQL", "FastAPI"})

        # 2. Unconfirmed skills MUST NOT produce job match percentage
        r_jobs_before = self.client.get("/api/v1/student/jobs")
        self.assertEqual(r_jobs_before.status_code, 200)
        self.assertFalse(r_jobs_before.json()["has_confirmed_skills"])
        self.assertIsNone(r_jobs_before.json()["jobs"][0]["match"])

        # 3. Student edits, adds AWS manually, removes nothing, confirms & saves
        r_confirm = self.client.put(
            "/api/v1/student/skills/confirm",
            json={
                "skills": [
                    {"name": "Python", "category": "Programming Languages", "source": "cv_extracted"},
                    {"name": "React", "category": "Frontend Development", "source": "cv_extracted"},
                    {"name": "PostgreSQL", "category": "Databases", "source": "cv_extracted"},
                    {"name": "FastAPI", "category": "Backend Development", "source": "cv_extracted"},
                    {"name": "AWS", "category": "Cloud Technologies", "source": "manually_added"},
                ]
            },
        )
        self.assertEqual(r_confirm.status_code, 200)
        self.assertTrue(r_confirm.json()["has_confirmed_skills"])
        self.assertEqual(len(r_confirm.json()["confirmed_skills"]), 5)

        # 4. Explore Jobs now calculates 4/5 = 80% deterministically (AWS optional excluded)
        r_jobs_after = self.client.get("/api/v1/student/jobs")
        self.assertEqual(r_jobs_after.status_code, 200)
        self.assertTrue(r_jobs_after.json()["has_confirmed_skills"])
        match = r_jobs_after.json()["jobs"][0]["match"]
        self.assertEqual(match["match_percentage"], 80)
        self.assertEqual(match["matched_skills"], ["Python", "React", "FastAPI", "PostgreSQL"])
        self.assertEqual(match["missing_skills"], ["Docker"])
        self.assertEqual(match["matched_optional_skills"], ["AWS"])

        # 5. Dashboard summary shows confirmed skills & never treats them as assessment-verified
        r_dash = self.client.get("/api/v1/student/dashboard/summary")
        self.assertEqual(r_dash.status_code, 200)
        dash = r_dash.json()
        self.assertEqual(dash["stats"]["confirmed_skills"], 5)
        self.assertEqual(dash["stats"]["verified_skills"], 0)
        self.assertEqual(dash["profile_completion"]["completed_steps"], 3)
        self.assertEqual(dash["job_matches"][0]["match_percentage"], 80)

        # 6. Student removes FastAPI and re-confirms -> match drops to 60%
        r_update = self.client.put(
            "/api/v1/student/skills/confirm",
            json={
                "skills": [
                    {"name": "Python", "category": "Programming Languages", "source": "cv_extracted"},
                    {"name": "React", "category": "Frontend Development", "source": "cv_extracted"},
                    {"name": "PostgreSQL", "category": "Databases", "source": "cv_extracted"},
                ]
            },
        )
        self.assertEqual(r_update.status_code, 200)
        r_det = self.client.get(f"/api/v1/student/jobs/{job_id}")
        self.assertEqual(r_det.json()["match"]["match_percentage"], 60)
        self.assertIn("FastAPI", r_det.json()["match"]["missing_skills"])

        # 7. Isolation: Bob sees ZERO of Alice's skills and no match
        app.dependency_overrides[get_current_user] = lambda: self.bob
        r_bob_skills = self.client.get("/api/v1/student/skills")
        self.assertEqual(r_bob_skills.status_code, 200)
        self.assertEqual(r_bob_skills.json()["skills"], [])
        self.assertFalse(r_bob_skills.json()["has_confirmed_skills"])

        # 8. RBAC: HR blocked from student skills & CV analyze
        app.dependency_overrides[get_current_user] = lambda: self.hr
        self.assertEqual(self.client.get("/api/v1/student/skills").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/student/cv/analyze").status_code, 403)

    def test_unauthenticated_skill_endpoints_return_401(self) -> None:
        self.assertEqual(self.client.get("/api/v1/student/skills").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/student/cv/analyze").status_code, 401)
        self.assertEqual(
            self.client.put("/api/v1/student/skills/confirm", json={"skills": []}).status_code,
            401,
        )

    def test_invalid_gemini_output_is_rejected_and_not_saved(self) -> None:
        cv_path = "users/stu-alice/documents/uuid-alice.pdf"
        self.db.student_profiles["stu-alice"] = {
            "user_id": "stu-alice",
            "cv_storage_path": cv_path,
            "cv_filename": "alice.pdf",
        }
        app.dependency_overrides[get_storage_service] = lambda: FakeCVStorage(
            {cv_path: b"%PDF-1.7"}
        )
        app.dependency_overrides[get_current_user] = lambda: self.alice

        with (
            patch(
                "app.services.student_skills_service.extract_cv_text",
                return_value=("Enough text " * 10, 120),
            ),
            patch(
                "app.services.student_skills_service.analyze_cv_text_with_gemini",
                side_effect=AppError(
                    "AI analysis returned an invalid response format. No skills were saved.",
                    502,
                    "GEMINI_INVALID_OUTPUT",
                ),
            ),
        ):
            r = self.client.post("/api/v1/student/cv/analyze")

        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["error"]["code"], "GEMINI_INVALID_OUTPUT")
        self.assertEqual(len(self.db.student_skills), 0)
        self.assertEqual(self.db.cv_extractions[-1]["status"], "failed")

    def _make_fake_api_error(self, code: int, status_text: str, message: str) -> Exception:
        class FakeAPIError(Exception):
            def __init__(self) -> None:
                super().__init__(message)
                self.code = code
                self.status = status_text

        return FakeAPIError()

    def _make_fake_response(self, text: str, model_version: str = "gemini-3.5-flash-lite") -> Any:
        class FakeResponse:
            pass

        r = FakeResponse()
        r.text = text
        r.model_version = model_version
        return r

    def test_gemini_retries_transient_503_504_429_and_succeeds(self) -> None:
        from app.services import gemini_cv_service

        valid_payload = json.dumps(
            {
                "skills": [
                    {"name": "py", "category": "Programming Language", "evidence": "Used Python"}
                ],
                "education": [],
                "projects": [],
                "certifications": [],
                "experience": [],
            }
        )
        calls: List[str] = []

        class FakeModels:
            def generate_content(self, model: str, contents: str, config: Any) -> Any:
                calls.append(model)
                if len(calls) == 1:
                    raise self_err_503
                if len(calls) == 2:
                    raise self_err_504
                return fake_ok

        self_err_503 = self._make_fake_api_error(503, "UNAVAILABLE", "Service overloaded")
        self_err_504 = self._make_fake_api_error(504, "DEADLINE_EXCEEDED", "Deadline expired")
        fake_ok = self._make_fake_response(valid_payload, model_version="gemini-3.6-flash")

        class FakeClient:
            def __init__(self, api_key: str, http_options: Any = None) -> None:
                self.models = FakeModels()
                self.http_options = http_options

        with (
            patch.object(gemini_cv_service.settings, "GEMINI_API_KEY", "fake-test-key-123456"),
            patch.object(gemini_cv_service.settings, "GEMINI_MODEL", "gemini-3.6-flash"),
            patch.object(gemini_cv_service.settings, "GEMINI_FALLBACK_MODELS", ""),
            patch.object(gemini_cv_service.settings, "GEMINI_MAX_RETRIES", 2),
            patch.object(gemini_cv_service.settings, "GEMINI_TIMEOUT_SECONDS", 15.0),
            patch("google.genai.Client", FakeClient),
            patch("app.services.gemini_cv_service.time.sleep") as mock_sleep,
        ):
            analysis, model_used = gemini_cv_service.analyze_cv_text_with_gemini("Skills: Python")

        self.assertEqual(len(calls), 3)
        self.assertEqual(mock_sleep.call_count, 2)
        self.assertEqual(model_used, "gemini-3.6-flash")
        self.assertEqual([s.name for s in analysis.skills], ["Python"])

        # Also test 429 rate-limit retry succeeds on attempt 2
        calls.clear()
        err_429 = self._make_fake_api_error(429, "RESOURCE_EXHAUSTED", "Quota exceeded")

        class FakeModels429:
            def generate_content(self, model: str, contents: str, config: Any) -> Any:
                calls.append(model)
                if len(calls) == 1:
                    raise err_429
                return fake_ok

        class FakeClient429:
            def __init__(self, api_key: str, http_options: Any = None) -> None:
                self.models = FakeModels429()

        with (
            patch.object(gemini_cv_service.settings, "GEMINI_API_KEY", "fake-test-key-123456"),
            patch.object(gemini_cv_service.settings, "GEMINI_MODEL", "gemini-3.6-flash"),
            patch.object(gemini_cv_service.settings, "GEMINI_FALLBACK_MODELS", ""),
            patch.object(gemini_cv_service.settings, "GEMINI_MAX_RETRIES", 2),
            patch("google.genai.Client", FakeClient429),
            patch("app.services.gemini_cv_service.time.sleep") as mock_sleep2,
        ):
            analysis2, _ = gemini_cv_service.analyze_cv_text_with_gemini("Skills: Python")

        self.assertEqual(len(calls), 2)
        self.assertEqual(mock_sleep2.call_count, 1)
        self.assertEqual([s.name for s in analysis2.skills], ["Python"])

    def test_gemini_permanent_errors_do_not_retry(self) -> None:
        from app.services import gemini_cv_service

        for code, expected_err_code in (
            (400, "GEMINI_INVALID_REQUEST"),
            (401, "GEMINI_AUTH_ERROR"),
            (403, "GEMINI_AUTH_ERROR"),
            (404, "GEMINI_MODEL_NOT_FOUND"),
        ):
            attempts = 0
            err = self._make_fake_api_error(code, "ERROR", f"Permanent {code}")

            class FakeModelsPerm:
                def generate_content(self, model: str, contents: str, config: Any) -> Any:
                    nonlocal attempts
                    attempts += 1
                    raise err

            class FakeClientPerm:
                def __init__(self, api_key: str, http_options: Any = None) -> None:
                    self.models = FakeModelsPerm()

            with (
                patch.object(gemini_cv_service.settings, "GEMINI_API_KEY", "fake-test-key-123456"),
                patch.object(gemini_cv_service.settings, "GEMINI_MODEL", "gemini-3.6-flash"),
                patch.object(gemini_cv_service.settings, "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite"),
                patch.object(gemini_cv_service.settings, "GEMINI_MAX_RETRIES", 2),
                patch("google.genai.Client", FakeClientPerm),
                patch("app.services.gemini_cv_service.time.sleep") as mock_sleep,
            ):
                with self.assertRaises(AppError) as ctx:
                    gemini_cv_service.analyze_cv_text_with_gemini("Skills: Python")

            self.assertEqual(attempts, 1, f"Expected no retry for HTTP {code}")
            self.assertEqual(mock_sleep.call_count, 0)
            self.assertEqual(ctx.exception.code, expected_err_code)

    def test_gemini_exhausted_timeout_writes_single_failed_extraction_and_uses_fallback(self) -> None:
        from app.services import gemini_cv_service

        cv_path = "users/stu-alice/documents/uuid-alice.pdf"
        self.db.student_profiles["stu-alice"] = {
            "user_id": "stu-alice",
            "cv_storage_path": cv_path,
            "cv_filename": "alice.pdf",
        }
        app.dependency_overrides[get_storage_service] = lambda: FakeCVStorage(
            {cv_path: b"%PDF-1.7"}
        )
        app.dependency_overrides[get_current_user] = lambda: self.alice

        # Case A: Exhausted retries with no fallback -> 504, 1 failed DB row, 0 skills
        attempts = 0
        err_504 = self._make_fake_api_error(504, "DEADLINE_EXCEEDED", "Deadline expired")

        class FakeModelsTimeout:
            def generate_content(self, model: str, contents: str, config: Any) -> Any:
                nonlocal attempts
                attempts += 1
                raise err_504

        class FakeClientTimeout:
            def __init__(self, api_key: str, http_options: Any = None) -> None:
                self.models = FakeModelsTimeout()

        with (
            patch(
                "app.services.student_skills_service.extract_cv_text",
                return_value=("Skills: Python, React " * 5, 100),
            ),
            patch.object(gemini_cv_service.settings, "GEMINI_API_KEY", "fake-test-key-123456"),
            patch.object(gemini_cv_service.settings, "GEMINI_MODEL", "gemini-3.6-flash"),
            patch.object(gemini_cv_service.settings, "GEMINI_FALLBACK_MODELS", ""),
            patch.object(gemini_cv_service.settings, "GEMINI_MAX_RETRIES", 2),
            patch("google.genai.Client", FakeClientTimeout),
            patch("app.services.gemini_cv_service.time.sleep"),
        ):
            resp = self.client.post("/api/v1/student/cv/analyze")

        self.assertEqual(resp.status_code, 504)
        self.assertEqual(resp.json()["error"]["code"], "GEMINI_TIMEOUT")
        self.assertEqual(attempts, 3)
        self.assertEqual(len(self.db.cv_extractions), 1)
        self.assertEqual(self.db.cv_extractions[0]["status"], "failed")
        self.assertEqual(len(self.db.student_skills), 0)

        # Case B: Primary times out, configured fallback succeeds with no duplicate skills
        seen_models: List[str] = []
        valid_payload = json.dumps(
            {
                "skills": [
                    {"name": "Python", "category": "Programming Languages", "evidence": "Built APIs"}
                ],
                "education": [],
                "projects": [],
                "certifications": [],
                "experience": [],
            }
        )
        ok_resp = self._make_fake_response(valid_payload, model_version="gemini-3.5-flash-lite")

        class FakeModelsFallback:
            def generate_content(self, model: str, contents: str, config: Any) -> Any:
                seen_models.append(model)
                if model == "gemini-3.6-flash":
                    raise err_504
                return ok_resp

        class FakeClientFallback:
            def __init__(self, api_key: str, http_options: Any = None) -> None:
                self.models = FakeModelsFallback()

        with (
            patch.object(gemini_cv_service.settings, "GEMINI_API_KEY", "fake-test-key-123456"),
            patch.object(gemini_cv_service.settings, "GEMINI_MODEL", "gemini-3.6-flash"),
            patch.object(gemini_cv_service.settings, "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite"),
            patch.object(gemini_cv_service.settings, "GEMINI_MAX_RETRIES", 1),
            patch("google.genai.Client", FakeClientFallback),
            patch("app.services.gemini_cv_service.time.sleep"),
        ):
            analysis, model_used = gemini_cv_service.analyze_cv_text_with_gemini("Skills: Python")

        self.assertEqual(seen_models, ["gemini-3.6-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"])
        self.assertEqual(model_used, "gemini-3.5-flash-lite")
        self.assertEqual([s.name for s in analysis.skills], ["Python"])


if __name__ == "__main__":
    unittest.main()
