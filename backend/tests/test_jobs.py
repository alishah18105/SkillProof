"""Unit & RBAC tests for HR Job Management and Student Job Visibility.

NOTE: Uses an in-memory fake Supabase client so tests run safely offline
without touching live production/staging data.

Run from workspace root:
    backend\\.venv\\Scripts\\python.exe -m unittest discover -s backend/tests -v
"""

import sys
import uuid
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.db.supabase import get_supabase_client
from app.main import app
from app.schemas.auth import UserProfile


class FakeJobsSupabase:
    """In-memory fake supporting jobs, applicants, and hr_profiles queries."""

    def __init__(self) -> None:
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.applicants: List[Dict[str, Any]] = []
        self.hr_profiles: Dict[str, Dict[str, Any]] = {
            "hr-a": {"user_id": "hr-a", "company_name": "Acme Labs"},
            "hr-b": {"user_id": "hr-b", "company_name": "Beta Corp"},
        }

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
        if table == "jobs":
            source = list(self.jobs.values())
        elif table == "applicants":
            source = list(self.applicants)
        elif table == "hr_profiles":
            source = list(self.hr_profiles.values())
        else:
            source = []
        return [dict(r) for r in source if self._matches(r, filters)]

    async def insert_one(self, table: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if table == "jobs":
            now = datetime.now(timezone.utc).isoformat()
            row = {
                "id": str(uuid.uuid4()),
                "created_at": now,
                "updated_at": now,
                **payload,
            }
            self.jobs[row["id"]] = row
            return dict(row)
        return payload

    async def update(
        self, table: str, filters: Dict[str, str], payload: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        if table == "jobs":
            updated = []
            for row in self.jobs.values():
                if self._matches(row, filters):
                    row.update(payload)
                    row["updated_at"] = datetime.now(timezone.utc).isoformat()
                    updated.append(dict(row))
            return updated
        return []


def _valid_job_payload(**overrides: Any) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "title": "Junior Backend Engineer",
        "description": "Build and maintain Python APIs backed by PostgreSQL.",
        "required_skills": ["Python", "FastAPI", "python", "SQL"],
        "optional_skills": ["Docker", "Redis"],
        "employment_type": "Full-time",
        "work_arrangement": "Hybrid",
        "location": "Lahore, Pakistan",
        "working_hours": "Mon-Fri, 9 AM - 5 PM PKT",
        "salary_disclosed": True,
        "salary_details": "PKR 150,000 - 200,000 / month",
        "assessment_required": True,
        "assessment_duration_mins": 60,
        "status": "draft",
    }
    data.update(overrides)
    return data


class JobManagementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.db = FakeJobsSupabase()
        self.hr_a = UserProfile(
            id="hr-a", email="a@acme.com", role="hr", full_name="Alice HR"
        )
        self.hr_b = UserProfile(
            id="hr-b", email="b@beta.com", role="hr", full_name="Bob HR"
        )
        self.student = UserProfile(
            id="stu-1", email="s@uni.edu", role="student", full_name="Sara Student"
        )
        app.dependency_overrides.clear()
        app.dependency_overrides[get_supabase_client] = lambda: self.db

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_unauthenticated_job_endpoints_return_401(self) -> None:
        self.assertEqual(self.client.get("/api/v1/hr/jobs").status_code, 401)
        self.assertEqual(
            self.client.post("/api/v1/hr/jobs", json=_valid_job_payload()).status_code,
            401,
        )
        self.assertEqual(self.client.get("/api/v1/student/jobs").status_code, 401)

    def test_hr_create_edit_publish_close_and_counts(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.hr_a

        # Create draft job (also verifies skill deduplication)
        r_create = self.client.post("/api/v1/hr/jobs", json=_valid_job_payload())
        self.assertEqual(r_create.status_code, 201)
        job = r_create.json()
        job_id = job["id"]
        self.assertEqual(job["hr_user_id"], "hr-a")
        self.assertEqual(job["status"], "draft")
        self.assertEqual(job["required_skills"], ["Python", "FastAPI", "SQL"])
        self.assertIsNone(job["published_at"])
        self.assertEqual(self.db.jobs[job_id]["status"], "draft")

        # Edit job & hide salary + disable assessment
        r_edit = self.client.patch(
            f"/api/v1/hr/jobs/{job_id}",
            json={
                "title": "Junior Python Engineer",
                "salary_disclosed": False,
                "assessment_required": False,
            },
        )
        self.assertEqual(r_edit.status_code, 200)
        edited = r_edit.json()
        self.assertEqual(edited["title"], "Junior Python Engineer")
        self.assertIsNone(edited["salary_details"])
        self.assertIsNone(edited["assessment_duration_mins"])

        # Publish job (maps to DB enum 'open')
        r_pub = self.client.post(f"/api/v1/hr/jobs/{job_id}/publish")
        self.assertEqual(r_pub.status_code, 200)
        self.assertEqual(r_pub.json()["status"], "published")
        self.assertIsNotNone(r_pub.json()["published_at"])
        self.assertEqual(self.db.jobs[job_id]["status"], "open")

        # Seed applicants and check real counts
        self.db.applicants.extend(
            [
                {"job_id": job_id, "status": "applied"},
                {"job_id": job_id, "status": "shortlisted"},
            ]
        )
        r_list = self.client.get("/api/v1/hr/jobs?status=published")
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(
            r_list.json()["counts"],
            {"all": 1, "published": 1, "draft": 0, "closed": 0, "archived": 0},
        )
        self.assertEqual(r_list.json()["jobs"][0]["applicants_count"], 2)

        # Dashboard summary reflects real counts
        r_dash = self.client.get("/api/v1/hr/dashboard/summary")
        self.assertEqual(r_dash.status_code, 200)
        stats = r_dash.json()["stats"]
        self.assertEqual(stats["active_jobs"], 1)
        self.assertEqual(stats["total_applicants"], 2)
        self.assertEqual(stats["shortlisted_candidates"], 1)

        # Close job
        r_close = self.client.post(f"/api/v1/hr/jobs/{job_id}/close")
        self.assertEqual(r_close.status_code, 200)
        self.assertEqual(r_close.json()["status"], "closed")
        self.assertIsNotNone(r_close.json()["closed_at"])
        self.assertEqual(self.db.jobs[job_id]["status"], "closed")

    def test_job_validation_rules(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.hr_a

        # Empty required skills rejected
        bad_skills = self.client.post(
            "/api/v1/hr/jobs", json=_valid_job_payload(required_skills=[])
        )
        self.assertEqual(bad_skills.status_code, 422)

        # Assessment required without duration rejected
        bad_dur = self.client.post(
            "/api/v1/hr/jobs",
            json=_valid_job_payload(assessment_required=True, assessment_duration_mins=None),
        )
        self.assertEqual(bad_dur.status_code, 422)

        # Hidden salary strips salary_details automatically
        hidden_sal = self.client.post(
            "/api/v1/hr/jobs",
            json=_valid_job_payload(salary_disclosed=False, salary_details="$100k"),
        )
        self.assertEqual(hidden_sal.status_code, 201)
        self.assertIsNone(hidden_sal.json()["salary_details"])

    def test_student_sees_only_published_jobs_and_cannot_mutate(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        draft_id = self.client.post(
            "/api/v1/hr/jobs", json=_valid_job_payload(title="Secret Draft", status="draft")
        ).json()["id"]
        # Under approved Phase 3 rules, jobs with assessment_required=True must
        # approve a 30-MCQ template before publishing; publish non-assessment jobs directly.
        r_blocked = self.client.post(
            "/api/v1/hr/jobs",
            json=_valid_job_payload(title="Blocked Role", status="published", assessment_required=True),
        )
        self.assertEqual(r_blocked.status_code, 409)
        self.assertEqual(r_blocked.json()["error"]["code"], "ASSESSMENT_NOT_READY")

        pub_id = self.client.post(
            "/api/v1/hr/jobs",
            json=_valid_job_payload(
                title="Public Role",
                status="published",
                assessment_required=False,
                assessment_duration_mins=None,
            ),
        ).json()["id"]
        closed_id = self.client.post(
            "/api/v1/hr/jobs",
            json=_valid_job_payload(
                title="Old Role",
                status="published",
                assessment_required=False,
                assessment_duration_mins=None,
            ),
        ).json()["id"]
        self.client.post(f"/api/v1/hr/jobs/{closed_id}/close")

        # Switch to Student
        app.dependency_overrides[get_current_user] = lambda: self.student
        r_jobs = self.client.get("/api/v1/student/jobs")
        self.assertEqual(r_jobs.status_code, 200)
        jobs = r_jobs.json()["jobs"]
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["id"], pub_id)
        self.assertEqual(jobs[0]["company_name"], "Acme Labs")
        self.assertNotIn("hr_user_id", jobs[0])

        # Draft & closed hidden on detail endpoint
        self.assertEqual(self.client.get(f"/api/v1/student/jobs/{draft_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/student/jobs/{closed_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/student/jobs/{pub_id}").status_code, 200)

        # Student forbidden from all HR job operations
        self.assertEqual(self.client.get("/api/v1/hr/jobs").status_code, 403)
        self.assertEqual(
            self.client.post("/api/v1/hr/jobs", json=_valid_job_payload()).status_code, 403
        )
        self.assertEqual(
            self.client.patch(f"/api/v1/hr/jobs/{pub_id}", json={"title": "Hacked"}).status_code,
            403,
        )
        self.assertEqual(self.client.post(f"/api/v1/hr/jobs/{pub_id}/publish").status_code, 403)
        self.assertEqual(self.client.post(f"/api/v1/hr/jobs/{pub_id}/close").status_code, 403)

    def test_hr_cannot_access_or_modify_another_hr_job(self) -> None:
        app.dependency_overrides[get_current_user] = lambda: self.hr_a
        job_id = self.client.post(
            "/api/v1/hr/jobs", json=_valid_job_payload(title="Acme Exclusive")
        ).json()["id"]

        # Switch to HR B
        app.dependency_overrides[get_current_user] = lambda: self.hr_b
        self.assertEqual(self.client.get("/api/v1/hr/jobs").json()["jobs"], [])

        r_get = self.client.get(f"/api/v1/hr/jobs/{job_id}")
        self.assertEqual(r_get.status_code, 403)
        self.assertEqual(r_get.json()["error"]["code"], "JOB_OWNERSHIP_REQUIRED")

        r_patch = self.client.patch(f"/api/v1/hr/jobs/{job_id}", json={"title": "Stolen"})
        self.assertEqual(r_patch.status_code, 403)
        self.assertEqual(r_patch.json()["error"]["code"], "JOB_OWNERSHIP_REQUIRED")

        self.assertEqual(self.client.post(f"/api/v1/hr/jobs/{job_id}/publish").status_code, 403)
        self.assertEqual(self.client.post(f"/api/v1/hr/jobs/{job_id}/close").status_code, 403)


if __name__ == "__main__":
    unittest.main()
