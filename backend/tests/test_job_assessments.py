"""Comprehensive unit & RBAC tests for Phase 3 HR Job Assessments & Applicants.

Uses an in-memory fake Supabase client simulating the 5 hardened Phase 3 RPCs
and mocked Gemini responses so tests run cleanly offline without touching
production Supabase.
"""

import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import httpx
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.errors import AppError
from app.db.supabase import extract_rpc_error_code, get_supabase_client
from app.main import app
from app.schemas.auth import UserProfile
from app.services.storage_service import get_storage_service


def _make_30_questions(prefix: str = "Q") -> List[Dict[str, Any]]:
    skills = ["Python", "FastAPI", "PostgreSQL"]
    diffs = ["Beginner", "Intermediate", "Advanced"]
    out: List[Dict[str, Any]] = []
    for i in range(30):
        sk = skills[i % 3]
        out.append(
            {
                "skill_name": sk,
                "normalized_skill_key": sk.lower(),
                "difficulty": diffs[i % 3],
                "question_text": f"{prefix} technical question number {i + 1} about {sk}?",
                "options": [
                    {"key": "A", "text": f"Option A {prefix} {i + 1}"},
                    {"key": "B", "text": f"Option B {prefix} {i + 1}"},
                    {"key": "C", "text": f"Option C {prefix} {i + 1}"},
                    {"key": "D", "text": f"Option D {prefix} {i + 1}"},
                ],
                "correct_option": "A",
                "explanation": f"Secret explanation {i + 1}.",
                "source": "ai_generated",
            }
        )
    return out


class FakeStorage:
    async def create_signed_url(self, path: str) -> tuple[str, int]:
        return f"https://signed.example.local/{path}", 300


class FakePhase3Supabase:
    """In-memory database + RPC simulator matching Phase 3 SQL contracts."""

    def __init__(self) -> None:
        self.users: Dict[str, Dict[str, Any]] = {
            "hr-a": {"id": "hr-a", "email": "hr-a@acme.com", "full_name": "Alice HR", "role": "hr"},
            "hr-b": {"id": "hr-b", "email": "hr-b@beta.com", "full_name": "Bob HR", "role": "hr"},
            "stu-1": {"id": "stu-1", "email": "s1@uni.edu", "full_name": "Sara One", "role": "student"},
            "stu-2": {"id": "stu-2", "email": "s2@uni.edu", "full_name": "Omar Two", "role": "student"},
        }
        self.hr_profiles: Dict[str, Dict[str, Any]] = {
            "hr-a": {"user_id": "hr-a", "company_name": "Acme Labs"},
            "hr-b": {"user_id": "hr-b", "company_name": "Beta Corp"},
        }
        self.student_profiles: Dict[str, Dict[str, Any]] = {
            "stu-1": {"user_id": "stu-1", "cv_storage_path": "users/stu-1/documents/sara.pdf"},
            "stu-2": {"user_id": "stu-2", "cv_storage_path": "users/stu-2/documents/omar.pdf"},
        }
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.templates: Dict[str, Dict[str, Any]] = {}
        self.template_questions: List[Dict[str, Any]] = []
        self.applicants: List[Dict[str, Any]] = []
        self.assessments: Dict[str, Dict[str, Any]] = {}
        self.assessment_questions: List[Dict[str, Any]] = []
        self.assessment_responses: List[Dict[str, Any]] = []
        self.assessment_results: List[Dict[str, Any]] = []
        self.integrity_events: List[Dict[str, Any]] = []

    def _table(self, name: str) -> List[Dict[str, Any]]:
        mapping = {
            "users": list(self.users.values()),
            "hr_profiles": list(self.hr_profiles.values()),
            "student_profiles": list(self.student_profiles.values()),
            "jobs": list(self.jobs.values()),
            "job_assessment_templates": list(self.templates.values()),
            "job_assessment_template_questions": self.template_questions,
            "applicants": self.applicants,
            "assessments": list(self.assessments.values()),
            "assessment_questions": self.assessment_questions,
            "assessment_responses": self.assessment_responses,
            "assessment_results": self.assessment_results,
            "assessment_integrity_events": self.integrity_events,
        }
        return mapping.get(name, [])

    def _matches(self, row: Dict[str, Any], filters: Optional[Dict[str, str]]) -> bool:
        if not filters:
            return True
        for col, expr in filters.items():
            val = row.get(col)
            if expr.startswith("eq."):
                if str(val) != expr[3:]:
                    return False
            elif expr.startswith("in.(") and expr.endswith(")"):
                allowed = {x.strip() for x in expr[4:-1].split(",") if x.strip()}
                if str(val) not in allowed:
                    return False
        return True

    async def select_one(self, table: str, filters: Dict[str, str], columns: str = "*") -> Optional[Dict[str, Any]]:
        rows = await self.select_many(table, filters=filters, columns=columns)
        return rows[0] if rows else None

    async def select_many(
        self, table: str, filters: Optional[Dict[str, str]] = None, columns: str = "*", order: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        rows = [dict(r) for r in self._table(table) if self._matches(r, filters)]
        if order and rows:
            field = order.split(",")[0].split(".")[0]
            reverse = ".desc" in order.split(",")[0]
            rows.sort(
                key=lambda r: (r.get(field) is None, r.get(field) if r.get(field) is not None else 0),
                reverse=reverse,
            )
        return rows

    async def insert_one(self, table: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        row = {"id": str(uuid.uuid4()), "created_at": now, "updated_at": now, **payload}
        if table == "jobs":
            self.jobs[row["id"]] = row
        elif table == "job_assessment_templates":
            self.templates[row["id"]] = row
        elif table == "assessment_integrity_events":
            row["occurred_at"] = now
            self.integrity_events.append(row)
        return dict(row)

    async def update(self, table: str, filters: Dict[str, str], payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        updated: List[Dict[str, Any]] = []
        now = datetime.now(timezone.utc).isoformat()
        targets = (
            self.jobs.values()
            if table == "jobs"
            else self.templates.values()
            if table == "job_assessment_templates"
            else self.applicants
            if table == "applicants"
            else self.assessments.values()
            if table == "assessments"
            else []
        )
        for row in targets:
            if self._matches(row, filters):
                row.update(payload)
                row["updated_at"] = now
                updated.append(dict(row))
        return updated

    async def delete(self, table: str, filters: Dict[str, str]) -> List[Dict[str, Any]]:
        if table == "job_assessment_template_questions":
            deleted_qs: List[Dict[str, Any]] = []
            remaining_qs: List[Dict[str, Any]] = []
            for q in self.template_questions:
                if self._matches(q, filters):
                    tpl = self.templates.get(q["template_id"])
                    if tpl is None:
                        raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_APPROVED_REQUIRES_DRAFT")
                    if tpl["status"] == "locked":
                        raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_LOCKED")
                    if tpl["status"] != "draft":
                        raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_APPROVED_REQUIRES_DRAFT")
                    deleted_qs.append(q)
                else:
                    remaining_qs.append(q)
            self.template_questions = remaining_qs
            return deleted_qs

        if table == "job_assessment_templates":
            deleted_tpls: List[Dict[str, Any]] = []
            for tid, tpl in list(self.templates.items()):
                if not self._matches(tpl, filters):
                    continue
                if tpl["status"] == "locked":
                    raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_LOCKED_CANNOT_DELETE")
                if tpl["status"] != "draft":
                    raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_APPROVED_REQUIRES_DRAFT")
                # Faithfully mirror PostgreSQL ON DELETE CASCADE bug: if child questions still exist
                # when deleting the parent template, trg_prevent_locked_template_q_mutation sees NULL!
                if any(q["template_id"] == tid for q in self.template_questions):
                    raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_APPROVED_REQUIRES_DRAFT")
                deleted_tpls.append(self.templates.pop(tid))
            return deleted_tpls

        if table != "jobs":
            return []
        deleted: List[Dict[str, Any]] = []
        for jid, row in list(self.jobs.items()):
            if not self._matches(row, filters):
                continue
            # Simulate PostgreSQL triggers prevent_locked_job_delete & prevent_locked_template_delete
            tpl = next((t for t in self.templates.values() if t["job_id"] == jid), None)
            if tpl and tpl["status"] == "locked":
                raise AppError("db", 502, "DATABASE_ERROR", rpc_code="JOB_HAS_LOCKED_ASSESSMENT")
            if any(a["job_id"] == jid and a["assessment_type"] == "job_assigned" for a in self.assessments.values()):
                raise AppError("db", 502, "DATABASE_ERROR", rpc_code="JOB_HAS_ASSESSMENT_ATTEMPTS")
            if tpl and tpl["status"] == "approved":
                raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_APPROVED_REQUIRES_DRAFT")
            if tpl:
                # Mirror real PostgreSQL ON DELETE CASCADE order (parent deleted before child trigger fires!)
                if any(q["template_id"] == tpl["id"] for q in self.template_questions):
                    raise AppError("db", 502, "DATABASE_ERROR", rpc_code="TEMPLATE_APPROVED_REQUIRES_DRAFT")
                self.templates.pop(tpl["id"], None)
            deleted.append(self.jobs.pop(jid))
        return deleted

    async def rpc(self, fn_name: str, params: Dict[str, Any]) -> Any:
        now = datetime.now(timezone.utc)
        if fn_name == "replace_job_template_questions":
            tpl = self.templates.get(params["p_template_id"])
            if not tpl:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="TEMPLATE_NOT_FOUND")
            if tpl["hr_user_id"] != params["p_hr_user_id"]:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="HR_OWNERSHIP_REQUIRED")
            if tpl["status"] == "locked":
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="TEMPLATE_LOCKED")
            qs = params["p_questions"]
            if not (1 <= len(qs) <= 30):
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="INVALID_QUESTION_COUNT")
            tpl["status"] = "draft"
            tpl["approved_at"] = None
            tpl["approved_by"] = None
            tpl["model_used"] = params.get("p_model_used")
            self.template_questions = [q for q in self.template_questions if q["template_id"] != tpl["id"]]
            for i, q in enumerate(qs):
                self.template_questions.append(
                    {
                        "id": str(uuid.uuid4()),
                        "template_id": tpl["id"],
                        "order_index": i,
                        **q,
                    }
                )
            return len(qs)

        if fn_name == "apply_for_job":
            job = self.jobs.get(params["p_job_id"])
            if not job:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="JOB_NOT_FOUND")
            if job["status"] != "open":
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="JOB_NOT_OPEN")
            uid = params["p_student_user_id"]
            if any(a["job_id"] == job["id"] and a["student_user_id"] == uid for a in self.applicants):
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ALREADY_APPLIED")
            if job["assessment_required"]:
                tpl = next((t for t in self.templates.values() if t["job_id"] == job["id"]), None)
                if not tpl or tpl["status"] not in ("approved", "locked"):
                    raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_NOT_READY")
            # Phase 4: apply_for_job always initializes recruitment status to 'applied'.
            st = "applied"
            aid = str(uuid.uuid4())
            self.applicants.append(
                {
                    "id": aid,
                    "job_id": job["id"],
                    "student_user_id": uid,
                    "cv_storage_path": params.get("p_cv_storage_path"),
                    "status": st,
                    "assessment_id": None,
                    "applied_at": now.isoformat(),
                    "updated_by_hr_at": None,
                }
            )
            return {"applicant_id": aid, "status": st, "assessment_required": job["assessment_required"], "assessment_id": None}

        if fn_name == "start_job_assessment":
            job_id = params["p_job_id"]
            uid = params["p_student_user_id"]
            app_row = next((a for a in self.applicants if a["job_id"] == job_id and a["student_user_id"] == uid), None)
            if not app_row:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="APPLICANT_NOT_FOUND")
            if app_row["status"] not in ("applied", "assessment_invited"):
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="APPLICANT_INELIGIBLE")
            existing = next((a for a in self.assessments.values() if a["job_id"] == job_id and a["student_user_id"] == uid and a["assessment_type"] == "job_assigned"), None)
            if existing:
                if existing["status"] in ("submitted", "evaluated"):
                    raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_ALREADY_COMPLETED")
                return {"assessment_id": existing["id"], "already_started": True, "expires_at": existing["expires_at"]}
            tpl = next((t for t in self.templates.values() if t["job_id"] == job_id and t["status"] in ("approved", "locked")), None)
            if not tpl:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_NOT_READY")
            tpl_qs = [q for q in self.template_questions if q["template_id"] == tpl["id"]]
            if len(tpl_qs) != 30:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_NOT_READY")
            tpl["status"] = "locked"
            aid = str(uuid.uuid4())
            exp = (now + timedelta(minutes=15)).isoformat()
            self.assessments[aid] = {
                "id": aid,
                "job_id": job_id,
                "template_id": tpl["id"],
                "student_user_id": uid,
                "assessment_type": "job_assigned",
                "status": "in_progress",
                "question_count": 30,
                "started_at": now.isoformat(),
                "expires_at": exp,
                "submitted_at": None,
                "auto_submitted": False,
                "created_at": now.isoformat(),
            }
            for i, q in enumerate(tpl_qs):
                self.assessment_questions.append(
                    {
                        "id": str(uuid.uuid4()),
                        "assessment_id": aid,
                        "order_index": i,
                        "skill_name": q["skill_name"],
                        "normalized_skill_key": q["normalized_skill_key"],
                        "difficulty": q["difficulty"],
                        "question_text": q["question_text"],
                        "options": q["options"],
                        "correct_option": q["correct_option"],
                        "explanation": q["explanation"],
                    }
                )
            app_row["assessment_id"] = aid
            return {"assessment_id": aid, "already_started": False, "expires_at": exp}

        if fn_name == "save_job_assessment_progress":
            a = self.assessments.get(params["p_assessment_id"])
            if not a or a["student_user_id"] != params["p_student_user_id"]:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_NOT_FOUND")
            if datetime.fromisoformat(a["expires_at"]) <= now:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_EXPIRED")
            for ans in params["p_answers"]:
                existing = next((r for r in self.assessment_responses if r["assessment_id"] == a["id"] and r["question_id"] == ans["question_id"]), None)
                if existing:
                    existing["selected_option"] = ans["selected_option"]
                else:
                    self.assessment_responses.append(
                        {"assessment_id": a["id"], "question_id": ans["question_id"], "selected_option": ans["selected_option"], "is_correct": False}
                    )
            return len(params["p_answers"])

        if fn_name == "submit_job_assessment":
            a = self.assessments.get(params["p_assessment_id"])
            if not a or a["student_user_id"] != params["p_student_user_id"]:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_NOT_FOUND")
            exp_dt = datetime.fromisoformat(a["expires_at"])
            auto_sub = exp_dt <= now
            if auto_sub and params["p_answers"]:
                raise AppError("db", 502, "DATABASE_RPC_ERROR", rpc_code="ASSESSMENT_EXPIRED")
            if not auto_sub:
                for ans in params["p_answers"]:
                    existing = next((r for r in self.assessment_responses if r["assessment_id"] == a["id"] and r["question_id"] == ans["question_id"]), None)
                    if existing:
                        existing["selected_option"] = ans["selected_option"]
                    else:
                        self.assessment_responses.append(
                            {"assessment_id": a["id"], "question_id": ans["question_id"], "selected_option": ans["selected_option"], "is_correct": False}
                        )
            qs = [q for q in self.assessment_questions if q["assessment_id"] == a["id"]]
            rmap = {r["question_id"]: r for r in self.assessment_responses if r["assessment_id"] == a["id"]}
            correct = 0
            for q in qs:
                r = rmap.get(q["id"])
                ok = bool(r and r["selected_option"] == q["correct_option"])
                if r:
                    r["is_correct"] = ok
                if ok:
                    correct += 1
            pct = round((correct / 30.0) * 100.0, 2)
            band = "PASS" if pct >= 70.0 else ("BORDERLINE" if pct >= 50.0 else "FAIL")
            a["status"] = "evaluated"
            a["auto_submitted"] = auto_sub
            a["submitted_at"] = (exp_dt if auto_sub else now).isoformat()
            self.assessment_results.append(
                {
                    "id": str(uuid.uuid4()),
                    "assessment_id": a["id"],
                    "student_user_id": a["student_user_id"],
                    "overall_score": pct,
                    "marks_obtained": correct,
                    "total_marks": 30,
                    "result_band": band,
                    "skill_breakdown": {"Python": {"correct": correct // 3, "total": 10}},
                    "strengths": ["Python"] if pct >= 70 else [],
                    "weaknesses": [] if pct >= 70 else ["PostgreSQL"],
                    "recommendations": [],
                    "ai_feedback": f"Scored {correct}/30 ({pct}%)",
                    "evidence_type": "job_assigned",
                    "evaluated_at": now.isoformat(),
                }
            )
            # Phase 4: submitting an assessment NEVER alters applicants.status.
            return {"assessment_id": a["id"], "marks_obtained": correct, "total_marks": 30, "result_band": band, "auto_submitted": auto_sub}

        raise NotImplementedError(fn_name)


class Phase3JobAssessmentsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.db = FakePhase3Supabase()
        self.hr_a = UserProfile(id="hr-a", email="hr-a@acme.com", role="hr", full_name="Alice HR")
        self.hr_b = UserProfile(id="hr-b", email="hr-b@beta.com", role="hr", full_name="Bob HR")
        self.stu_1 = UserProfile(id="stu-1", email="s1@uni.edu", role="student", full_name="Sara One")
        self.stu_2 = UserProfile(id="stu-2", email="s2@uni.edu", role="student", full_name="Omar Two")
        app.dependency_overrides.clear()
        app.dependency_overrides[get_supabase_client] = lambda: self.db
        app.dependency_overrides[get_storage_service] = lambda: FakeStorage()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def _create_draft_assessment_job(self, hr_user: UserProfile, title: str = "Backend Engineer") -> str:
        app.dependency_overrides[get_current_user] = lambda: hr_user
        r = self.client.post(
            "/api/v1/hr/jobs",
            json={
                "title": title,
                "description": "Build FastAPI services with PostgreSQL and Python.",
                "required_skills": ["Python", "FastAPI", "PostgreSQL"],
                "employment_type": "Full-time",
                "work_arrangement": "Remote",
                "experience_level": "Junior",
                "assessment_required": True,
                "assessment_duration_mins": 15,
                "status": "draft",
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def test_extract_rpc_error_code_never_leaks_sql(self) -> None:
        r_good = httpx.Response(400, json={"message": "ASSESSMENT_NOT_READY", "details": "secret sql"})
        r_bad = httpx.Response(400, json={"message": "ERROR: syntax error at SELECT * FROM users"})
        self.assertEqual(extract_rpc_error_code(r_good), "ASSESSMENT_NOT_READY")
        self.assertIsNone(extract_rpc_error_code(r_bad))

    def test_existing_open_job_without_template_blocks_applications(self) -> None:
        # Simulate live Python Developer Intern row (open, assessment_required=True, no template)
        job_id = str(uuid.uuid4())
        self.db.jobs[job_id] = {
            "id": job_id,
            "hr_user_id": "hr-a",
            "title": "Python Developer Intern",
            "description": "Internship role.",
            "required_skills": ["Python", "FastAPI"],
            "optional_skills": [],
            "employment_type": "Internship",
            "work_arrangement": "Remote",
            "experience_level": None,
            "salary_disclosed": False,
            "assessment_required": True,
            "assessment_duration_mins": 15,
            "status": "open",
            "published_at": datetime.now(timezone.utc).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        r_list = self.client.get("/api/v1/student/jobs")
        self.assertEqual(r_list.status_code, 200)
        self.assertFalse(r_list.json()["jobs"][0]["assessment_ready"])

        r_apply = self.client.post(f"/api/v1/student/jobs/{job_id}/apply", json={"use_saved_cv": True})
        self.assertEqual(r_apply.status_code, 409)
        self.assertEqual(r_apply.json()["error"]["code"], "ASSESSMENT_NOT_READY")

    def test_full_end_to_end_phase3_workflow_and_security(self) -> None:
        job_id = self._create_draft_assessment_job(self.hr_a)

        # Cannot publish before template approval
        r_pub_early = self.client.post(f"/api/v1/hr/jobs/{job_id}/publish")
        self.assertEqual(r_pub_early.status_code, 409)

        # Generate 30 MCQs via mocked Gemini
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("AI"), "gemini-3.5-flash-lite"),
        ):
            r_gen = self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/generate")
        self.assertEqual(r_gen.status_code, 200)
        self.assertEqual(len(r_gen.json()["questions"]), 30)
        self.assertTrue(r_gen.json()["can_approve"])

        # Replace 1 question using AI
        single_rep = {
            "skill_name": "Python",
            "normalized_skill_key": "python",
            "difficulty": "Intermediate",
            "question_text": "Replaced unique Python comprehension question?",
            "options": [
                {"key": "A", "text": "Rep A"},
                {"key": "B", "text": "Rep B"},
                {"key": "C", "text": "Rep C"},
                {"key": "D", "text": "Rep D"},
            ],
            "correct_option": "A",
            "explanation": "Rep explanation.",
            "source": "ai_replaced",
        }
        with patch(
            "app.services.job_assessment_service.generate_single_replacement_mcq",
            return_value=(single_rep, "gemini-3.5-flash-lite"),
        ):
            r_rep = self.client.post(
                f"/api/v1/hr/jobs/{job_id}/assessment-template/replace-question-ai",
                json={"order_index": 0, "guidance": "Focus on comprehensions"},
            )
        self.assertEqual(r_rep.status_code, 200)
        self.assertEqual(r_rep.json()["questions"][0]["source"], "ai_replaced")

        # Approve template & publish job
        r_app = self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/approve")
        self.assertEqual(r_app.status_code, 200)
        self.assertEqual(r_app.json()["status"], "approved")

        r_pub = self.client.post(f"/api/v1/hr/jobs/{job_id}/publish")
        self.assertEqual(r_pub.status_code, 200)
        self.assertTrue(r_pub.json()["assessment_ready"])

        # Student 1 applies (applicant created, assessment NOT started yet)
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        r_apply = self.client.post(f"/api/v1/student/jobs/{job_id}/apply", json={"use_saved_cv": True})
        self.assertEqual(r_apply.status_code, 201)
        self.assertIsNone(r_apply.json()["assessment_id"])
        app_id_1 = r_apply.json()["applicant_id"]

        # Duplicate apply rejected
        self.assertEqual(self.client.post(f"/api/v1/student/jobs/{job_id}/apply").status_code, 409)

        # Instructions show eligible and ready
        r_inst = self.client.get(f"/api/v1/student/jobs/{job_id}/assessment/instructions")
        self.assertEqual(r_inst.status_code, 200)
        self.assertTrue(r_inst.json()["can_start"])
        self.assertEqual(r_inst.json()["question_count"], 30)
        self.assertEqual(r_inst.json()["duration_mins"], 15)

        # Student starts assessment — NO correct_option or explanation exposed!
        r_start = self.client.post(f"/api/v1/student/jobs/{job_id}/assessment/start")
        self.assertEqual(r_start.status_code, 200)
        session = r_start.json()
        aid_1 = session["assessment_id"]
        self.assertEqual(len(session["questions"]), 30)
        for q in session["questions"]:
            self.assertNotIn("correct_option", q)
            self.assertNotIn("explanation", q)

        # Student cannot access HR endpoints or HR template
        self.assertEqual(self.client.get(f"/api/v1/hr/jobs/{job_id}/assessment-template").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/hr/applicants").status_code, 403)

        # Cross-student isolation: stu-2 cannot view stu-1's assessment
        app.dependency_overrides[get_current_user] = lambda: self.stu_2
        self.assertEqual(self.client.get(f"/api/v1/student/job-assessments/{aid_1}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/student/job-assessments/{aid_1}/result").status_code, 404)

        # Back to stu-1: log advisory integrity event & autosave 24 correct answers
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        r_ev = self.client.post(
            f"/api/v1/student/job-assessments/{aid_1}/integrity-events",
            json={"event_type": "tab_hidden", "metadata": {"count": 1}},
        )
        self.assertEqual(r_ev.status_code, 200)
        self.assertTrue(r_ev.json()["recorded"])

        ans_24 = [{"question_id": q["id"], "selected_option": "A"} for q in session["questions"][:24]]
        r_prog = self.client.patch(
            f"/api/v1/student/job-assessments/{aid_1}/progress",
            json={"answers": ans_24},
        )
        self.assertEqual(r_prog.status_code, 200)

        # Submit -> result MUST be strictly non-leaking!
        r_sub = self.client.post(
            f"/api/v1/student/job-assessments/{aid_1}/submit",
            json={"answers": ans_24},
        )
        self.assertEqual(r_sub.status_code, 200)
        res = r_sub.json()
        self.assertEqual(res["marks_obtained"], 24)
        self.assertEqual(res["total_marks"], 30)
        self.assertEqual(res["overall_score"], 80.0)
        self.assertEqual(res["result_band"], "PASS")
        self.assertNotIn("correct_option", res)
        self.assertNotIn("explanation", res)
        self.assertNotIn("question_reviews", res)

        # HR A cannot edit locked template
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        self.assertEqual(
            self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/generate").status_code,
            409,
        )

        # HR B cannot view HR A's applicant or template
        app.dependency_overrides[get_current_user] = lambda: self.hr_b
        self.assertEqual(self.client.get(f"/api/v1/hr/jobs/{job_id}/assessment-template").status_code, 403)
        self.assertEqual(self.client.get(f"/api/v1/hr/applicants/{app_id_1}").status_code, 403)

        # HR A sees applicant with integrity count, HR-only question review, and updates status independently
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_apps = self.client.get(f"/api/v1/hr/applicants?job_id={job_id}&sort_by=score_desc")
        self.assertEqual(r_apps.status_code, 200)
        self.assertEqual(r_apps.json()["total"], 1)
        self.assertEqual(r_apps.json()["applicants"][0]["integrity_event_count"], 1)
        self.assertEqual(r_apps.json()["applicants"][0]["result_band"], "PASS")

        r_detail = self.client.get(f"/api/v1/hr/applicants/{app_id_1}")
        self.assertEqual(r_detail.status_code, 200)
        detail = r_detail.json()
        self.assertEqual(len(detail["question_reviews"]), 30)
        self.assertEqual(detail["integrity_events"][0]["event_type"], "tab_hidden")
        self.assertIn("cv_signed_url", detail)

        # HR status update does NOT overwrite assessment score
        r_st = self.client.patch(
            f"/api/v1/hr/applicants/{app_id_1}/status",
            json={"status": "shortlisted"},
        )
        self.assertEqual(r_st.status_code, 200)
        r_detail_after = self.client.get(f"/api/v1/hr/applicants/{app_id_1}").json()
        self.assertEqual(r_detail_after["status"], "shortlisted")
        self.assertEqual(r_detail_after["marks_obtained"], 24)
        self.assertEqual(r_detail_after["result_band"], "PASS")

        # Duplicate candidate compare IDs rejected (BUG #12 fix)
        r_dup_cmp = self.client.get(f"/api/v1/hr/applicants/compare?ids={app_id_1},{app_id_1}")
        self.assertEqual(r_dup_cmp.status_code, 400)
        self.assertEqual(r_dup_cmp.json()["error"]["code"], "INVALID_COMPARE_COUNT")

        # Second attempt rejected (one-attempt rule)
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        r_retry = self.client.post(f"/api/v1/student/jobs/{job_id}/assessment/start")
        self.assertEqual(r_retry.status_code, 403)  # Applicant already shortlisted (ineligible)

    def test_resume_preserves_timer_and_expiry_lazy_finalizes_for_hr(self) -> None:
        job_id = self._create_draft_assessment_job(self.hr_a, title="Data Engineer")
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("DE"), "gemini-3.5-flash-lite"),
        ):
            self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/generate")
        self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/approve")
        self.client.post(f"/api/v1/hr/jobs/{job_id}/publish")

        # Student 1 starts & answers 15 correctly
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        app_id_1 = self.client.post(f"/api/v1/student/jobs/{job_id}/apply").json()["applicant_id"]
        s1 = self.client.post(f"/api/v1/student/jobs/{job_id}/assessment/start").json()
        aid_1 = s1["assessment_id"]
        exp_1 = s1["expires_at"]

        # Refresh / resume returns SAME assessment_id & expires_at (timer cannot reset!)
        s1_resume = self.client.get(f"/api/v1/student/job-assessments/{aid_1}").json()
        self.assertEqual(s1_resume["assessment_id"], aid_1)
        self.assertEqual(s1_resume["expires_at"], exp_1)
        self.assertTrue(s1_resume["already_started"])

        ans_15 = [{"question_id": q["id"], "selected_option": "A"} for q in s1["questions"][:15]]
        self.client.patch(f"/api/v1/student/job-assessments/{aid_1}/progress", json={"answers": ans_15})

        # Simulate clock passing expires_at (zero grace period)
        self.db.assessments[aid_1]["expires_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=5)
        ).isoformat()

        # HR opens applicants list -> lazy finalize updates assessment to 'completed'
        # while recruitment status remains strictly HR-controlled ('applied')!
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_list = self.client.get(f"/api/v1/hr/applicants?job_id={job_id}")
        self.assertEqual(r_list.status_code, 200)
        list_body = r_list.json()
        row = list_body["applicants"][0]
        self.assertEqual(row["status"], "applied")
        self.assertEqual(row["assessment_status"], "completed")
        self.assertEqual(list_body["counts_by_assessment"]["completed"], 1)
        self.assertEqual(row["marks_obtained"], 15)
        self.assertEqual(row["overall_score"], 50.0)
        self.assertEqual(row["result_band"], "BORDERLINE")
        self.assertTrue(row["auto_submitted"])

        # Student checks result -> sees BORDERLINE 15/30 (50%) and NO answer keys
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        r_res = self.client.get(f"/api/v1/student/job-assessments/{aid_1}/result").json()
        self.assertEqual(r_res["result_band"], "BORDERLINE")
        self.assertTrue(r_res["auto_submitted"])
        self.assertNotIn("correct_option", r_res)
        self.assertNotIn("explanation", r_res)

        # Student 2 also applies/completes -> compare 2 unique candidates succeeds!
        app.dependency_overrides[get_current_user] = lambda: self.stu_2
        app_id_2 = self.client.post(f"/api/v1/student/jobs/{job_id}/apply").json()["applicant_id"]
        s2 = self.client.post(f"/api/v1/student/jobs/{job_id}/assessment/start").json()
        ans_27 = [{"question_id": q["id"], "selected_option": "A"} for q in s2["questions"][:27]]
        self.client.post(f"/api/v1/student/job-assessments/{s2['assessment_id']}/submit", json={"answers": ans_27})

        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_cmp = self.client.get(f"/api/v1/hr/applicants/compare?ids={app_id_1},{app_id_2}")
        self.assertEqual(r_cmp.status_code, 200)
        self.assertEqual(len(r_cmp.json()["candidates"]), 2)
        self.assertEqual(r_list.status_code, 200)

    def test_delete_archive_and_reopen_job_lifecycle(self) -> None:
        # 1. Delete unused draft job with approved (unlocked) template & 0 applicants -> succeeds!
        unused_job_id = self._create_draft_assessment_job(self.hr_a, title="Mistake Posting")
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("DEL"), "gemini-3.5-flash-lite"),
        ):
            self.client.post(f"/api/v1/hr/jobs/{unused_job_id}/assessment-template/generate")
        self.assertEqual(
            self.client.post(f"/api/v1/hr/jobs/{unused_job_id}/assessment-template/approve").status_code,
            200,
        )
        # Before deletion, can_delete is True (no applicants, no attempts, not locked)
        r_meta = self.client.get(f"/api/v1/hr/jobs/{unused_job_id}")
        self.assertTrue(r_meta.json()["can_delete"])

        # Cross-HR and student cannot delete
        app.dependency_overrides[get_current_user] = lambda: self.hr_b
        self.assertEqual(self.client.delete(f"/api/v1/hr/jobs/{unused_job_id}").status_code, 403)
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        self.assertEqual(self.client.delete(f"/api/v1/hr/jobs/{unused_job_id}").status_code, 403)

        # Owner HR A deletes cleanly (demotes unused approved template -> draft -> cascade delete)
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_del = self.client.delete(f"/api/v1/hr/jobs/{unused_job_id}")
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(r_del.json()["deleted"])
        self.assertNotIn(unused_job_id, self.db.jobs)

        # 2. Protected job with applicant + locked assessment cannot be deleted
        job_id = self._create_draft_assessment_job(self.hr_a, title="Protected Role")
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("PRO"), "gemini-3.5-flash-lite"),
        ):
            self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/generate")
        self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/approve")
        self.client.post(f"/api/v1/hr/jobs/{job_id}/publish")

        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        app_id = self.client.post(f"/api/v1/student/jobs/{job_id}/apply").json()["applicant_id"]
        session = self.client.post(f"/api/v1/student/jobs/{job_id}/assessment/start").json()
        aid = session["assessment_id"]
        ans_21 = [{"question_id": q["id"], "selected_option": "A"} for q in session["questions"][:21]]
        self.client.post(f"/api/v1/student/job-assessments/{aid}/submit", json={"answers": ans_21})

        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        self.client.patch(f"/api/v1/hr/applicants/{app_id}/status", json={"status": "shortlisted"})

        r_protected = self.client.get(f"/api/v1/hr/jobs/{job_id}").json()
        self.assertFalse(r_protected["can_delete"])
        self.assertIn("locked", r_protected["delete_blocked_reason"].lower())

        r_del_blocked = self.client.delete(f"/api/v1/hr/jobs/{job_id}")
        self.assertEqual(r_del_blocked.status_code, 409)
        self.assertEqual(r_del_blocked.json()["error"]["code"], "JOB_HAS_LOCKED_ASSESSMENT")
        self.assertIn(job_id, self.db.jobs)

        # 3. Close open job -> hidden from students
        r_close = self.client.post(f"/api/v1/hr/jobs/{job_id}/close")
        self.assertEqual(r_close.status_code, 200)
        self.assertEqual(r_close.json()["status"], "closed")
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        self.assertEqual(self.client.get("/api/v1/student/jobs").json()["jobs"], [])

        # 4. Another HR cannot reopen or archive
        app.dependency_overrides[get_current_user] = lambda: self.hr_b
        self.assertEqual(self.client.post(f"/api/v1/hr/jobs/{job_id}/reopen").status_code, 403)
        self.assertEqual(self.client.post(f"/api/v1/hr/jobs/{job_id}/archive").status_code, 403)

        # 5. Reopen closed job -> visible to students & preserves existing applicant/score/status!
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_reopen = self.client.post(f"/api/v1/hr/jobs/{job_id}/reopen")
        self.assertEqual(r_reopen.status_code, 200)
        self.assertEqual(r_reopen.json()["status"], "published")
        self.assertIsNone(r_reopen.json()["closed_at"])

        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        pub_jobs = self.client.get("/api/v1/student/jobs").json()["jobs"]
        self.assertEqual(len(pub_jobs), 1)
        self.assertEqual(pub_jobs[0]["id"], job_id)

        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        detail = self.client.get(f"/api/v1/hr/applicants/{app_id}").json()
        self.assertEqual(detail["status"], "shortlisted")
        self.assertEqual(detail["marks_obtained"], 21)
        self.assertEqual(detail["result_band"], "PASS")

        # 6. Archive preserves history and hides job from students
        r_arch = self.client.post(f"/api/v1/hr/jobs/{job_id}/archive")
        self.assertEqual(r_arch.status_code, 200)
        self.assertEqual(r_arch.json()["status"], "archived")
        self.assertEqual(self.client.get("/api/v1/hr/jobs?status=archived").json()["counts"]["archived"], 1)
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        self.assertEqual(self.client.get("/api/v1/student/jobs").json()["jobs"], [])

        # 7. Closed job requiring assessment WITHOUT approved template cannot be reopened
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        no_tpl_id = str(uuid.uuid4())
        self.db.jobs[no_tpl_id] = {
            "id": no_tpl_id,
            "hr_user_id": "hr-a",
            "title": "Closed Unready Job",
            "description": "Needs assessment approval before reopening.",
            "required_skills": ["Python"],
            "optional_skills": [],
            "employment_type": "Full-time",
            "work_arrangement": "Remote",
            "salary_disclosed": False,
            "assessment_required": True,
            "assessment_duration_mins": 15,
            "status": "closed",
            "published_at": None,
            "closed_at": datetime.now(timezone.utc).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        r_reopen_blocked = self.client.post(f"/api/v1/hr/jobs/{no_tpl_id}/reopen")
        self.assertEqual(r_reopen_blocked.status_code, 409)
        self.assertEqual(r_reopen_blocked.json()["error"]["code"], "ASSESSMENT_NOT_READY")

        # Reopening an already-open job returns 409 JOB_NOT_CLOSED
        self.client.post(f"/api/v1/hr/jobs/{job_id}/reopen")
        r_reopen_open = self.client.post(f"/api/v1/hr/jobs/{job_id}/reopen")
        self.assertEqual(r_reopen_open.status_code, 409)
        self.assertEqual(r_reopen_open.json()["error"]["code"], "JOB_NOT_CLOSED")

    def test_delete_closed_job_with_draft_30q_template_and_protect_applicants(self) -> None:
        # Exact regression for live scenario: closed job with draft template containing 30 questions
        job_id = self._create_draft_assessment_job(self.hr_a, title="Closed Draft 30Q Role")
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("D30"), "gemini-3.5-flash-lite"),
        ):
            self.client.post(f"/api/v1/hr/jobs/{job_id}/assessment-template/generate")
        self.client.post(f"/api/v1/hr/jobs/{job_id}/close")

        r_del = self.client.delete(f"/api/v1/hr/jobs/{job_id}")
        self.assertEqual(r_del.status_code, 200, r_del.text)
        self.assertNotIn(job_id, self.db.jobs)
        self.assertEqual(
            [q for q in self.db.template_questions if q["question_text"].startswith("D30")],
            [],
        )

        # Job with applicant (even without started assessment!) must be protected
        app_job = self._create_draft_assessment_job(self.hr_a, title="Has Applicant Only")
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("APPO"), "gemini-3.5-flash-lite"),
        ):
            self.client.post(f"/api/v1/hr/jobs/{app_job}/assessment-template/generate")
        self.client.post(f"/api/v1/hr/jobs/{app_job}/assessment-template/approve")
        self.client.post(f"/api/v1/hr/jobs/{app_job}/publish")

        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        self.client.post(f"/api/v1/student/jobs/{app_job}/apply")

        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_blk = self.client.delete(f"/api/v1/hr/jobs/{app_job}")
        self.assertEqual(r_blk.status_code, 409)
        self.assertEqual(r_blk.json()["error"]["code"], "JOB_HAS_APPLICANTS")
        self.assertIn(app_job, self.db.jobs)
        # Template questions must remain completely untouched
        tpl = next(t for t in self.db.templates.values() if t["job_id"] == app_job)
        self.assertEqual(tpl["status"], "approved")
        self.assertEqual(
            len([q for q in self.db.template_questions if q["template_id"] == tpl["id"]]),
            30,
        )

    def test_phase4_recruitment_workflow_and_student_tracking(self) -> None:
        # Prepare Job A (assessment required) and Job B (no assessment required)
        job_a = self._create_draft_assessment_job(self.hr_a, title="Backend Engineer")
        with patch(
            "app.services.job_assessment_service.generate_job_assessment_mcqs",
            return_value=(_make_30_questions("P4"), "gemini-3.5-flash-lite"),
        ):
            self.client.post(f"/api/v1/hr/jobs/{job_a}/assessment-template/generate")
        self.client.post(f"/api/v1/hr/jobs/{job_a}/assessment-template/approve")
        self.client.post(f"/api/v1/hr/jobs/{job_a}/publish")

        job_b = self.client.post(
            "/api/v1/hr/jobs",
            json={
                "title": "Product Analyst",
                "description": "Analyze product metrics and partner with stakeholders.",
                "required_skills": ["SQL"],
                "employment_type": "Full-time",
                "work_arrangement": "Hybrid",
                "assessment_required": False,
                "status": "published",
            },
        ).json()["id"]

        # Scenario 1: Student 1 applies to Job A -> status=applied, assessment_status=pending
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        r_apply_a = self.client.post(f"/api/v1/student/jobs/{job_a}/apply")
        self.assertEqual(r_apply_a.status_code, 201)
        app_id_a = r_apply_a.json()["applicant_id"]
        self.assertEqual(r_apply_a.json()["status"], "applied")

        # Student 1 applies to Job B (no assessment) -> assessment_status=None
        r_apply_b = self.client.post(f"/api/v1/student/jobs/{job_b}/apply")
        self.assertEqual(r_apply_b.status_code, 201)

        r_my_apps = self.client.get("/api/v1/student/applications")
        self.assertEqual(r_my_apps.status_code, 200)
        my_apps = {a["job_id"]: a for a in r_my_apps.json()["applications"]}
        self.assertEqual(len(my_apps), 2)
        self.assertEqual(my_apps[job_a]["application_status"], "applied")
        self.assertEqual(my_apps[job_a]["assessment_status"], "pending")
        self.assertFalse(my_apps[job_a]["assessment_in_progress"])
        self.assertEqual(my_apps[job_a]["status_label"], "Applied")
        self.assertIsNone(my_apps[job_b]["assessment_status"])
        # Student payload never leaks HR-only fields or answer keys
        for item in my_apps.values():
            for forbidden in ("correct_option", "explanation", "question_reviews", "integrity_events", "ai_feedback", "hr_user_id", "student_email"):
                self.assertNotIn(forbidden, item)

        # Scenario 2: HR sees applied + pending independently
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        r_hr_init = self.client.get(f"/api/v1/hr/applicants?job_id={job_a}").json()
        self.assertEqual(r_hr_init["applicants"][0]["status"], "applied")
        self.assertEqual(r_hr_init["applicants"][0]["assessment_status"], "pending")
        self.assertEqual(r_hr_init["counts_by_assessment"]["pending"], 1)

        # Scenario 3: Student starts assessment + triggers advisory integrity event
        app.dependency_overrides[get_current_user] = lambda: self.stu_1
        session = self.client.post(f"/api/v1/student/jobs/{job_a}/assessment/start").json()
        aid = session["assessment_id"]
        self.client.post(
            f"/api/v1/student/job-assessments/{aid}/integrity-events",
            json={"event_type": "tab_hidden", "metadata": {"count": 1}},
        )
        r_in_prog = {a["job_id"]: a for a in self.client.get("/api/v1/student/applications").json()["applications"]}
        self.assertEqual(r_in_prog[job_a]["assessment_status"], "pending")
        self.assertTrue(r_in_prog[job_a]["assessment_in_progress"])

        # Scenario 4: Student submits -> assessment_status=completed, application_status STAYS applied!
        ans_24 = [{"question_id": q["id"], "selected_option": "A"} for q in session["questions"][:24]]
        r_sub = self.client.post(
            f"/api/v1/student/job-assessments/{aid}/submit",
            json={"answers": ans_24},
        )
        self.assertEqual(r_sub.status_code, 200)
        r_after = {a["job_id"]: a for a in self.client.get("/api/v1/student/applications").json()["applications"]}
        self.assertEqual(r_after[job_a]["assessment_status"], "completed")
        self.assertEqual(r_after[job_a]["application_status"], "applied")
        self.assertEqual(r_after[job_a]["marks_obtained"], 24)
        self.assertEqual(r_after[job_a]["total_marks"], 30)
        self.assertEqual(r_after[job_a]["overall_score"], 80.0)
        self.assertEqual(r_after[job_a]["result_band"], "PASS")

        # Scenario 5: HR dashboard counts completed assessments from assessments table
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        dash = self.client.get("/api/v1/hr/dashboard/summary").json()
        self.assertEqual(dash["stats"]["assessments_completed"], 1)

        # Scenario 6: Advisory integrity events stay intact inside HR View Details
        detail = self.client.get(f"/api/v1/hr/applicants/{app_id_a}").json()
        self.assertEqual(detail["integrity_event_count"], 1)
        self.assertEqual(detail["integrity_events"][0]["event_type"], "tab_hidden")

        # Scenario 7: HR updates through ALL 11 canonical statuses; student sees each immediately
        all_11 = [
            "applied",
            "under_review",
            "review_completed",
            "shortlisted",
            "interview_scheduled",
            "interview_completed",
            "offer_extended",
            "hired",
            "rejected",
            "withdrawn",
            "application_closed",
        ]
        for st in all_11:
            app.dependency_overrides[get_current_user] = lambda: self.hr_a
            r_upd = self.client.patch(
                f"/api/v1/hr/applicants/{app_id_a}/status",
                json={"status": st},
            )
            self.assertEqual(r_upd.status_code, 200, f"failed for {st}: {r_upd.text}")
            self.assertEqual(r_upd.json()["status"], st)

            # Verify HR filter finds it cleanly
            r_flt = self.client.get(f"/api/v1/hr/applicants?job_id={job_a}&status={st}")
            self.assertEqual(r_flt.status_code, 200)
            self.assertEqual(len(r_flt.json()["applicants"]), 1)

            # Verify Student sees the exact same status while assessment remains completed + 24/30!
            app.dependency_overrides[get_current_user] = lambda: self.stu_1
            stu_row = next(
                a for a in self.client.get("/api/v1/student/applications").json()["applications"]
                if a["job_id"] == job_a
            )
            self.assertEqual(stu_row["application_status"], st)
            self.assertEqual(stu_row["assessment_status"], "completed")
            self.assertEqual(stu_row["marks_obtained"], 24)
            self.assertEqual(stu_row["result_band"], "PASS")

        # Scenario 8: Invalid status is rejected with 422
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hr/applicants/{app_id_a}/status",
                json={"status": "not_a_real_status"},
            ).status_code,
            422,
        )

        # Scenario 9: Cross-student isolation & RBAC
        app.dependency_overrides[get_current_user] = lambda: self.stu_2
        self.assertEqual(self.client.get("/api/v1/student/applications").json()["applications"], [])
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hr/applicants/{app_id_a}/status",
                json={"status": "hired"},
            ).status_code,
            403,
        )

        # Unauthorized HR B cannot modify HR A's applicant
        app.dependency_overrides[get_current_user] = lambda: self.hr_b
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hr/applicants/{app_id_a}/status",
                json={"status": "rejected"},
            ).status_code,
            403,
        )

        # Scenario 10: Legacy DB enum rows normalize cleanly on both HR and Student endpoints
        legacy_row = next(ap for ap in self.db.applicants if ap["id"] == app_id_a)
        for legacy, expected in (
            ("assessment_invited", "applied"),
            ("assessment_completed", "applied"),
            ("interview_invited", "interview_scheduled"),
            ("screening", "under_review"),
        ):
            legacy_row["status"] = legacy
            app.dependency_overrides[get_current_user] = lambda: self.stu_1
            s_row = next(
                a for a in self.client.get("/api/v1/student/applications").json()["applications"]
                if a["job_id"] == job_a
            )
            self.assertEqual(s_row["application_status"], expected)
            app.dependency_overrides[get_current_user] = lambda: self.hr_a
            h_row = self.client.get(f"/api/v1/hr/applicants?job_id={job_a}").json()["applicants"][0]
            self.assertEqual(h_row["status"], expected)


if __name__ == "__main__":
    unittest.main()
