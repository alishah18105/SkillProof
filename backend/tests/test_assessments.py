"""Unit tests for Phase 2 AI-Powered Skill Self-Assessments.

Mocks Gemini API calls and Supabase RPC/tables to verify validation, option
shuffling, answer-key secrecy, deterministic scoring, anti-duplicate submission,
24-hour expiry, cross-student isolation, RBAC, and evidence separation.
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

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.errors import AppError
from app.db.supabase import get_supabase_client
from app.main import app
from app.schemas.assessment import GeminiMCQBatch, GeminiMCQItem, GeminiMCQOption
from app.schemas.auth import UserProfile
from app.services.assessment_scorer import score_assessment_deterministically
from app.services.gemini_mcq_service import (
    compute_difficulty_distribution,
    compute_skill_distribution,
    validate_and_prepare_mcqs,
)


def _build_valid_mcq_batch(
    skills: List[tuple],
    total_questions: int,
    difficulty: str = "Mixed",
) -> GeminiMCQBatch:
    skill_dist = compute_skill_distribution(skills, total_questions)
    diff_dist = compute_difficulty_distribution(total_questions, difficulty)  # type: ignore[arg-type]

    diff_pool: List[str] = []
    for level, cnt in diff_dist.items():
        diff_pool.extend([level] * cnt)

    items: List[GeminiMCQItem] = []
    idx = 0
    for skill_name, cnt in skill_dist.items():
        for j in range(cnt):
            level = diff_pool[idx]
            idx += 1
            items.append(
                GeminiMCQItem(
                    skill=skill_name,
                    difficulty=level,  # type: ignore[arg-type]
                    question=f"In {skill_name}, what is the recommended pattern for scenario {idx} ({j + 1})?",
                    options=[
                        GeminiMCQOption(key="A", text=f"Correct answer {skill_name} {idx}"),
                        GeminiMCQOption(key="B", text=f"Distractor one {skill_name} {idx}"),
                        GeminiMCQOption(key="C", text=f"Distractor two {skill_name} {idx}"),
                        GeminiMCQOption(key="D", text=f"Distractor three {skill_name} {idx}"),
                    ],
                    correct_option="A",
                    explanation=f"Option A explains the right {skill_name} behavior for case {idx}.",
                )
            )
    return GeminiMCQBatch(questions=items)


class FakeAssessmentSupabase:
    """In-memory fake simulating tables and atomic Phase 2 RPCs."""

    def __init__(self) -> None:
        self.student_skills: List[Dict[str, Any]] = []
        self.student_profiles: Dict[str, Dict[str, Any]] = {}
        self.assessments: Dict[str, Dict[str, Any]] = {}
        self.assessment_questions: Dict[str, Dict[str, Any]] = {}
        self.assessment_responses: Dict[tuple, Dict[str, Any]] = {}
        self.assessment_results: Dict[str, Dict[str, Any]] = {}  # keyed by assessment_id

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

    def _rows(self, table: str) -> List[Dict[str, Any]]:
        if table == "student_skills":
            return list(self.student_skills)
        if table == "student_profiles":
            return list(self.student_profiles.values())
        if table == "assessments":
            return list(self.assessments.values())
        if table == "assessment_questions":
            return list(self.assessment_questions.values())
        if table == "assessment_responses":
            return list(self.assessment_responses.values())
        if table == "assessment_results":
            return list(self.assessment_results.values())
        return []

    def _project(self, row: Dict[str, Any], columns: str) -> Dict[str, Any]:
        if columns == "*":
            return dict(row)
        cols = [c.strip() for c in columns.split(",") if c.strip()]
        return {c: row.get(c) for c in cols}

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
        rows = [r for r in self._rows(table) if self._matches(r, filters)]
        if order:
            if "order_index.asc" in order:
                rows.sort(key=lambda r: int(r.get("order_index") or 0))
            elif "created_at.desc" in order:
                rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
        return [self._project(r, columns) for r in rows]

    async def update(
        self, table: str, filters: Dict[str, str], payload: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        updated = []
        if table == "assessments":
            for row in self.assessments.values():
                if self._matches(row, filters):
                    row.update(payload)
                    updated.append(dict(row))
        return updated

    async def upsert_one(
        self, table: str, payload: Dict[str, Any], on_conflict: str
    ) -> Dict[str, Any]:
        if table == "assessment_responses":
            key = (str(payload["assessment_id"]), str(payload["question_id"]))
            existing = self.assessment_responses.get(key)
            if existing:
                existing.update(payload)
                return dict(existing)
            row = {"id": str(uuid.uuid4()), **payload}
            self.assessment_responses[key] = row
            return dict(row)
        return dict(payload)

    async def rpc(self, fn_name: str, params: Dict[str, Any]) -> Any:
        now = datetime.now(timezone.utc).isoformat()
        if fn_name == "create_self_assessment_with_questions":
            aid = str(uuid.uuid4())
            questions = params["p_questions"]
            if len(questions) != params["p_question_count"]:
                raise AppError("Invalid count", 502, "DATABASE_RPC_ERROR")
            self.assessments[aid] = {
                "id": aid,
                "job_id": None,
                "student_user_id": params["p_student_user_id"],
                "title": params["p_title"],
                "skill_domain": params["p_skill_domain"],
                "difficulty": params["p_difficulty"],
                "assessment_type": "self_assessment",
                "selected_skills": list(params["p_selected_skills"]),
                "question_count": params["p_question_count"],
                "model_used": params["p_model_used"],
                "status": "in_progress",
                "started_at": now,
                "submitted_at": None,
                "expires_at": params["p_expires_at"],
                "created_at": now,
            }
            for idx, q in enumerate(questions):
                qid = str(uuid.uuid4())
                self.assessment_questions[qid] = {
                    "id": qid,
                    "assessment_id": aid,
                    "order_index": idx,
                    "skill_name": q["skill_name"],
                    "normalized_skill_key": q["normalized_skill_key"],
                    "difficulty": q["difficulty"],
                    "question_text": q["question_text"],
                    "options": q["options"],
                    "correct_option": q["correct_option"],
                    "explanation": q["explanation"],
                    "created_at": now,
                }
            return aid

        if fn_name == "save_self_assessment_progress":
            aid = str(params["p_assessment_id"])
            uid = str(params["p_student_user_id"])
            assessment = self.assessments.get(aid)
            if not assessment or assessment["student_user_id"] != uid:
                raise AppError("Not found", 502, "DATABASE_RPC_ERROR")
            if assessment["status"] in ("submitted", "evaluated"):
                raise AppError("Already submitted", 502, "DATABASE_RPC_ERROR")
            if assessment["status"] == "expired":
                raise AppError("Expired", 502, "DATABASE_RPC_ERROR")
            saved = 0
            for ans in params["p_answers"]:
                qid = str(ans["question_id"])
                sel = str(ans["selected_option"]).upper()
                key = (aid, qid)
                existing = self.assessment_responses.get(key)
                if existing:
                    existing.update({"selected_option": sel, "is_correct": None, "answered_at": now})
                else:
                    self.assessment_responses[key] = {
                        "id": str(uuid.uuid4()),
                        "assessment_id": aid,
                        "question_id": qid,
                        "student_user_id": uid,
                        "selected_option": sel,
                        "is_correct": None,
                        "answered_at": now,
                    }
                saved += 1
            return saved

        if fn_name == "submit_self_assessment":
            aid = str(params["p_assessment_id"])
            uid = str(params["p_student_user_id"])
            assessment = self.assessments.get(aid)
            if not assessment or assessment["student_user_id"] != uid:
                raise AppError("Not found", 502, "DATABASE_RPC_ERROR")
            if assessment["status"] in ("submitted", "evaluated"):
                raise AppError("Already submitted", 502, "DATABASE_RPC_ERROR")
            q_for_a = [
                q for q in self.assessment_questions.values() if q["assessment_id"] == aid
            ]
            q_by_id = {q["id"]: q for q in q_for_a}
            correct = 0
            for ans in params["p_answers"]:
                qid = str(ans["question_id"])
                sel = str(ans["selected_option"]).upper()
                is_ok = sel == q_by_id[qid]["correct_option"]
                if is_ok:
                    correct += 1
                self.assessment_responses[(aid, qid)] = {
                    "id": str(uuid.uuid4()),
                    "assessment_id": aid,
                    "question_id": qid,
                    "student_user_id": uid,
                    "selected_option": sel,
                    "is_correct": is_ok,
                    "answered_at": now,
                }
            total = len(q_for_a)
            score = round((correct / total) * 100.0, 2)
            rid = str(uuid.uuid4())
            self.assessment_results[aid] = {
                "id": rid,
                "assessment_id": aid,
                "student_user_id": uid,
                "overall_score": score,
                "total_questions": total,
                "correct_count": correct,
                "incorrect_count": total - correct,
                "skill_breakdown": params["p_skill_breakdown"],
                "strengths": params["p_strengths"],
                "weaknesses": params["p_weaknesses"],
                "recommendations": params["p_recommendations"],
                "ai_feedback": params["p_ai_feedback"],
                "evaluator_model": "deterministic-mcq-scorer-v1",
                "evidence_type": "self_assessment",
                "evaluated_at": now,
            }
            assessment["status"] = "evaluated"
            assessment["submitted_at"] = now
            return {"result_id": rid, "overall_score": score}

        raise ValueError(f"Unexpected RPC: {fn_name}")


class SelfAssessmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.db = FakeAssessmentSupabase()
        self.alice = UserProfile(
            id="stu-alice", email="alice@uni.edu", role="student", full_name="Alice"
        )
        self.bob = UserProfile(
            id="stu-bob", email="bob@uni.edu", role="student", full_name="Bob"
        )
        self.hr = UserProfile(
            id="hr-1", email="hr@acme.com", role="hr", full_name="HR"
        )
        for name, key in [
            ("Python", "python"),
            ("React", "react"),
            ("FastAPI", "fastapi"),
            ("PostgreSQL", "postgresql"),
            ("Docker", "docker"),
            ("AWS", "aws"),
        ]:
            self.db.student_skills.append(
                {
                    "id": str(uuid.uuid4()),
                    "student_user_id": "stu-alice",
                    "name": name,
                    "normalized_key": key,
                    "category": "Tools & Technologies",
                    "source": "cv_extracted",
                    "is_confirmed": True,
                }
            )
        # Unconfirmed skill must NOT be allowed
        self.db.student_skills.append(
            {
                "id": str(uuid.uuid4()),
                "student_user_id": "stu-alice",
                "name": "Kubernetes",
                "normalized_key": "kubernetes",
                "category": "Cloud Technologies",
                "source": "cv_extracted",
                "is_confirmed": False,
            }
        )
        app.dependency_overrides.clear()
        app.dependency_overrides[get_supabase_client] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.alice

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_status_and_rbac(self) -> None:
        r = self.client.get("/api/v1/assessments/status")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ready"])
        self.assertEqual(body["allowed_question_counts"], [10, 15, 25, 30])
        self.assertEqual(body["default_question_count"], 15)
        self.assertEqual(body["max_selected_skills"], 5)

        app.dependency_overrides[get_current_user] = lambda: self.hr
        self.assertEqual(self.client.get("/api/v1/assessments/self").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/v1/assessments/self",
                json={"selected_skills": ["Python"], "question_count": 10},
            ).status_code,
            403,
        )

        app.dependency_overrides.pop(get_current_user, None)
        self.assertEqual(self.client.get("/api/v1/assessments/self").status_code, 401)

    def test_setup_validation_confirmed_skills_limits_and_counts(self) -> None:
        # Unconfirmed skill rejected
        r_unconf = self.client.post(
            "/api/v1/assessments/self",
            json={"selected_skills": ["Kubernetes"], "question_count": 10},
        )
        self.assertEqual(r_unconf.status_code, 400)
        self.assertEqual(r_unconf.json()["error"]["code"], "SKILL_NOT_CONFIRMED")

        # >5 skills rejected
        r_many = self.client.post(
            "/api/v1/assessments/self",
            json={
                "selected_skills": ["Python", "React", "FastAPI", "PostgreSQL", "Docker", "AWS"],
                "question_count": 15,
            },
        )
        self.assertEqual(r_many.status_code, 422)

        # Invalid question counts rejected
        for bad_count in (5, 12, 20, 35, 0):
            r_bad = self.client.post(
                "/api/v1/assessments/self",
                json={"selected_skills": ["Python"], "question_count": bad_count},
            )
            self.assertEqual(r_bad.status_code, 422, f"Count {bad_count} should fail")

    def test_skill_distribution_and_strict_mcq_validator(self) -> None:
        five_skills = [
            ("python", "Python"),
            ("react", "React"),
            ("fastapi", "FastAPI"),
            ("postgresql", "PostgreSQL"),
            ("docker", "Docker"),
        ]
        dist_10 = compute_skill_distribution(five_skills, 10)
        self.assertEqual(list(dist_10.values()), [2, 2, 2, 2, 2])
        dist_15 = compute_skill_distribution(five_skills, 15)
        self.assertEqual(list(dist_15.values()), [3, 3, 3, 3, 3])
        dist_25 = compute_skill_distribution(five_skills, 25)
        self.assertEqual(list(dist_25.values()), [5, 5, 5, 5, 5])
        dist_30 = compute_skill_distribution(five_skills, 30)
        self.assertEqual(list(dist_30.values()), [6, 6, 6, 6, 6])

        valid_batch = _build_valid_mcq_batch(five_skills, 10, "Mixed")
        diff_dist = compute_difficulty_distribution(10, "Mixed")
        prepared = validate_and_prepare_mcqs(
            valid_batch,
            requested_skills=five_skills,
            skill_distribution=dist_10,
            difficulty_distribution=diff_dist,
            total_questions=10,
            shuffle=True,
        )
        self.assertEqual(len(prepared), 10)
        # Verify shuffling preserved the exact correct option text
        for q in prepared:
            correct_text = next(o["text"] for o in q["options"] if o["key"] == q["correct_option"])
            self.assertTrue(correct_text.startswith("Correct answer "))

        # Duplicate options rejected
        dup_opt_batch = _build_valid_mcq_batch(five_skills, 10, "Mixed")
        dup_opt_batch.questions[0].options[1].text = dup_opt_batch.questions[0].options[0].text
        with self.assertRaises(ValueError):
            validate_and_prepare_mcqs(
                dup_opt_batch,
                requested_skills=five_skills,
                skill_distribution=dist_10,
                difficulty_distribution=diff_dist,
                total_questions=10,
            )

        # Duplicate question stem rejected
        dup_q_batch = _build_valid_mcq_batch(five_skills, 10, "Mixed")
        dup_q_batch.questions[1].question = dup_q_batch.questions[0].question
        with self.assertRaises(ValueError):
            validate_and_prepare_mcqs(
                dup_q_batch,
                requested_skills=five_skills,
                skill_distribution=dist_10,
                difficulty_distribution=diff_dist,
                total_questions=10,
            )

        # Unrequested skill rejected
        bad_skill_batch = _build_valid_mcq_batch(five_skills, 10, "Mixed")
        bad_skill_batch.questions[0].skill = "COBOL"
        with self.assertRaises(ValueError):
            validate_and_prepare_mcqs(
                bad_skill_batch,
                requested_skills=five_skills,
                skill_distribution=dist_10,
                difficulty_distribution=diff_dist,
                total_questions=10,
            )

        # Wrong count rejected
        short_batch = GeminiMCQBatch(questions=valid_batch.questions[:9])
        with self.assertRaises(ValueError):
            validate_and_prepare_mcqs(
                short_batch,
                requested_skills=five_skills,
                skill_distribution=dist_10,
                difficulty_distribution=diff_dist,
                total_questions=10,
            )

    def test_full_lifecycle_secrecy_resume_scoring_isolation_and_no_verification(self) -> None:
        skills_pair = [("python", "Python"), ("react", "React")]
        batch = _build_valid_mcq_batch(skills_pair, 10, "Mixed")

        with patch(
            "app.services.gemini_mcq_service.generate_structured_with_gemini",
            return_value=(batch, "gemini-3.5-flash-lite"),
        ):
            r_create = self.client.post(
                "/api/v1/assessments/self",
                json={"selected_skills": ["Python", "React"], "question_count": 10},
            )

        self.assertEqual(r_create.status_code, 201)
        session = r_create.json()
        aid = session["assessment"]["id"]
        self.assertEqual(session["assessment"]["assessment_type"], "self_assessment")
        self.assertEqual(len(session["questions"]), 10)

        # 1. CRITICAL SECURITY: correct_option / explanation / is_correct NEVER leaked pre-submit
        for q in session["questions"]:
            self.assertNotIn("correct_option", q)
            self.assertNotIn("explanation", q)
            self.assertNotIn("is_correct", q)

        # Result blocked before submission
        self.assertEqual(
            self.client.get(f"/api/v1/assessments/self/{aid}/result").status_code, 409
        )

        # 2. Save partial progress & simulate refresh / logout-login resume
        q0 = session["questions"][0]
        r_save = self.client.put(
            f"/api/v1/assessments/self/{aid}/answers",
            json={"answers": [{"question_id": q0["id"], "selected_option": "B"}]},
        )
        self.assertEqual(r_save.status_code, 200)

        r_resume = self.client.get(f"/api/v1/assessments/self/{aid}")
        self.assertEqual(r_resume.status_code, 200)
        self.assertEqual(r_resume.json()["saved_answers"], {q0["id"]: "B"})
        for q in r_resume.json()["questions"]:
            self.assertNotIn("correct_option", q)
            self.assertNotIn("explanation", q)

        # 3. Cross-student isolation: Bob cannot read/save/submit/view Alice's assessment
        app.dependency_overrides[get_current_user] = lambda: self.bob
        self.assertEqual(self.client.get(f"/api/v1/assessments/self/{aid}").status_code, 404)
        self.assertEqual(
            self.client.put(
                f"/api/v1/assessments/self/{aid}/answers",
                json={"answers": [{"question_id": q0["id"], "selected_option": "A"}]},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/assessments/self/{aid}/result").status_code, 404
        )
        app.dependency_overrides[get_current_user] = lambda: self.alice

        # 4. Deterministic grading: answer all Python correctly (5/5 = 100%) and React wrongly (0/5 = 0%)
        answers_payload = []
        for q_public in session["questions"]:
            q_db = self.db.assessment_questions[q_public["id"]]
            if q_db["skill_name"] == "Python":
                choice = q_db["correct_option"]
            else:
                choice = next(l for l in ("A", "B", "C", "D") if l != q_db["correct_option"])
            answers_payload.append({"question_id": q_public["id"], "selected_option": choice})

        # Incomplete submit rejected
        r_inc = self.client.post(
            f"/api/v1/assessments/self/{aid}/submit",
            json={"answers": answers_payload[:9]},
        )
        self.assertEqual(r_inc.status_code, 400)
        self.assertEqual(r_inc.json()["error"]["code"], "INCOMPLETE_ANSWERS")

        # Valid submit succeeds
        r_sub = self.client.post(
            f"/api/v1/assessments/self/{aid}/submit",
            json={"answers": answers_payload},
        )
        self.assertEqual(r_sub.status_code, 200)
        rep = r_sub.json()
        self.assertEqual(rep["evidence_type"], "self_assessment")
        self.assertEqual(rep["overall_score"], 50.0)
        self.assertEqual(rep["total_questions"], 10)
        self.assertEqual(rep["correct_count"], 5)
        self.assertEqual(rep["incorrect_count"], 5)
        self.assertEqual(rep["strengths"], ["Python"])
        self.assertEqual(rep["weaknesses"], ["React"])
        self.assertTrue(all(bool(q["explanation"]) for q in rep["questions"]))

        # 5. Duplicate submission & post-submit autosave overwrite strictly rejected with 409
        r_dup = self.client.post(
            f"/api/v1/assessments/self/{aid}/submit",
            json={"answers": answers_payload},
        )
        self.assertEqual(r_dup.status_code, 409)
        self.assertEqual(r_dup.json()["error"]["code"], "ASSESSMENT_ALREADY_SUBMITTED")

        r_late_save = self.client.put(
            f"/api/v1/assessments/self/{aid}/answers",
            json={"answers": [{"question_id": q0["id"], "selected_option": "D"}]},
        )
        self.assertEqual(r_late_save.status_code, 409)
        self.assertEqual(r_late_save.json()["error"]["code"], "ASSESSMENT_ALREADY_SUBMITTED")
        # Confirm graded response was NOT overwritten
        self.assertIsNotNone(self.db.assessment_responses[(aid, q0["id"])]["is_correct"])

        # Malformed UUID returns 404 (not 502)
        self.assertEqual(self.client.get("/api/v1/assessments/self/not-a-uuid").status_code, 404)

        # job_assigned assessment ID is isolated from self-assessment endpoints
        job_aid = str(uuid.uuid4())
        self.db.assessments[job_aid] = {
            "id": job_aid,
            "job_id": str(uuid.uuid4()),
            "student_user_id": "stu-alice",
            "title": "Job Assessment",
            "assessment_type": "job_assigned",
            "selected_skills": ["Python"],
            "question_count": 10,
            "difficulty": "Intermediate",
            "status": "in_progress",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.assertEqual(self.client.get(f"/api/v1/assessments/self/{job_aid}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/assessments/self/{job_aid}/result").status_code, 404)

        # 6. Evidence integrity: student_skills untouched
        for sk in self.db.student_skills:
            self.assertEqual(sk["source"], "cv_extracted")

        # 7. History persists & supports multiple attempts for same skills
        with patch(
            "app.services.gemini_mcq_service.generate_structured_with_gemini",
            return_value=(batch, "gemini-3.5-flash-lite"),
        ):
            r_create2 = self.client.post(
                "/api/v1/assessments/self",
                json={"selected_skills": ["Python", "React"], "question_count": 10},
            )
        self.assertEqual(r_create2.status_code, 201)
        r_hist = self.client.get("/api/v1/assessments/self")
        self.assertEqual(r_hist.status_code, 200)
        self.assertEqual(r_hist.json()["total"], 2)

    def test_24_hour_expiry_blocks_resume_save_and_submit(self) -> None:
        skills_pair = [("python", "Python")]
        batch = _build_valid_mcq_batch(skills_pair, 10, "Beginner")
        with patch(
            "app.services.gemini_mcq_service.generate_structured_with_gemini",
            return_value=(batch, "gemini-3.5-flash-lite"),
        ):
            r_create = self.client.post(
                "/api/v1/assessments/self",
                json={
                    "selected_skills": ["Python"],
                    "question_count": 10,
                    "difficulty": "Beginner",
                },
            )
        aid = r_create.json()["assessment"]["id"]
        q0 = r_create.json()["questions"][0]

        # Force expires_at into the past (>24h ago)
        self.db.assessments[aid]["expires_at"] = (
            datetime.now(timezone.utc) - timedelta(minutes=1)
        ).isoformat()

        r_get = self.client.get(f"/api/v1/assessments/self/{aid}")
        self.assertEqual(r_get.status_code, 200)
        self.assertEqual(r_get.json()["assessment"]["status"], "expired")

        r_save = self.client.put(
            f"/api/v1/assessments/self/{aid}/answers",
            json={"answers": [{"question_id": q0["id"], "selected_option": "A"}]},
        )
        self.assertEqual(r_save.status_code, 410)
        self.assertEqual(r_save.json()["error"]["code"], "ASSESSMENT_EXPIRED")

        r_sub = self.client.post(
            f"/api/v1/assessments/self/{aid}/submit",
            json={"answers": [{"question_id": q0["id"], "selected_option": "A"}]},
        )
        self.assertEqual(r_sub.status_code, 410)
        self.assertEqual(r_sub.json()["error"]["code"], "ASSESSMENT_EXPIRED")


if __name__ == "__main__":
    unittest.main()
