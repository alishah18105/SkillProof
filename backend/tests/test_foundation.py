"""Unit & integration tests for SkillProof Phase 1 backend & Supabase Storage.

NOTE: All Supabase Storage / DB tests here use explicit mocks/fakes so they run
safely offline. They do NOT represent live Firebase or Supabase connectivity.

Run from workspace root:
    backend\\.venv\\Scripts\\python.exe -m unittest backend/tests/test_foundation.py -v
"""

import asyncio
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from app.api.deps import get_current_user, require_hr, require_student
from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import init_firebase_admin
from app.db.supabase import build_supabase_headers, get_supabase_client
from app.main import app
from app.schemas.auth import UpdateProfileRequest, UserProfile
from app.services.auth_service import _validate_hr_authorization
from app.services.storage_service import (
    assert_owner_path,
    get_storage_service,
    validate_cv_file,
)


class FakeSupabaseDB:
    """In-memory fake for Supabase PostgREST used solely for unit tests."""

    def __init__(self, fail_upsert: bool = False) -> None:
        self.profiles: Dict[str, Dict[str, Any]] = {}
        self.fail_upsert = fail_upsert

    async def select_one(
        self, table: str, filters: Dict[str, str], columns: str = "*"
    ) -> Optional[Dict[str, Any]]:
        if table == "student_profiles":
            uid = filters.get("user_id", "").removeprefix("eq.")
            return self.profiles.get(uid)
        return None

    async def select_many(
        self,
        table: str,
        filters: Optional[Dict[str, str]] = None,
        columns: str = "*",
        order: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        return []

    async def delete(
        self, table: str, filters: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        return []

    async def upsert_one(
        self, table: str, payload: Dict[str, Any], on_conflict: str
    ) -> Dict[str, Any]:
        if self.fail_upsert:
            raise AppError("Simulated DB error", 502, "DATABASE_ERROR")
        if table == "student_profiles":
            uid = payload["user_id"]
            existing = dict(self.profiles.get(uid, {}))
            existing.update(payload)
            self.profiles[uid] = existing
            return existing
        return payload

    async def update(
        self, table: str, filters: Dict[str, str], payload: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        if table == "student_profiles":
            uid = filters.get("user_id", "").removeprefix("eq.")
            if uid in self.profiles:
                self.profiles[uid].update(payload)
                return [self.profiles[uid]]
        return []


class FakeSupabaseStorage:
    """In-memory fake for private Supabase Storage bucket `skillproof-documents`."""

    def __init__(self) -> None:
        self.objects: Dict[str, bytes] = {}
        self.deleted: List[str] = []

    async def check_bucket_accessible(self) -> bool:
        return True

    async def upload_object(
        self, storage_path: str, data: bytes, content_type: str
    ) -> str:
        self.objects[storage_path] = data
        return storage_path

    async def create_signed_url(
        self, storage_path: str, expires_in: Optional[int] = None
    ):
        ttl = expires_in or 300
        return (
            f"https://mock-project.supabase.co/storage/v1/object/sign/"
            f"skillproof-documents/{storage_path}?token=mock-short-lived&exp={ttl}",
            ttl,
        )

    async def delete_object(self, storage_path: str) -> None:
        self.objects.pop(storage_path, None)
        self.deleted.append(storage_path)


class BackendFoundationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        app.dependency_overrides.clear()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_health_endpoint_reports_honest_readiness(self) -> None:
        res = self.client.get("/api/v1/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        integrations = body["integrations"]
        self.assertIn("firebase_admin_ready", integrations)
        self.assertIn("app_check_enforced", integrations)
        self.assertIn("supabase_configured", integrations)
        self.assertIn("supabase_key_type", integrations)
        self.assertEqual(integrations["supabase_storage_bucket"], "skillproof-documents")
        self.assertIn("supabase_storage_reachable", integrations)

    def test_protected_routes_require_bearer_token(self) -> None:
        for path in [
            "/api/v1/auth/me",
            "/api/v1/student/dashboard/summary",
            "/api/v1/student/cv",
            "/api/v1/student/cv/signed-url",
            "/api/v1/hr/dashboard/summary",
            "/api/v1/assessments/status",
            "/api/v1/ai/status",
        ]:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 401, f"Expected 401 for {path}")
            self.assertEqual(res.json()["error"]["code"], "MISSING_TOKEN")

    def test_role_dependencies_block_cross_portal_access(self) -> None:
        student = UserProfile(
            id="uid-student",
            email="student@example.edu",
            role="student",
            full_name="Test Student",
        )
        hr = UserProfile(
            id="uid-hr",
            email="recruiter@company.com",
            role="hr",
            full_name="Test HR",
        )

        self.assertEqual(asyncio.run(require_student(student)).id, "uid-student")
        with self.assertRaises(AppError) as ctx:
            asyncio.run(require_hr(student))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.code, "HR_ROLE_REQUIRED")

        self.assertEqual(asyncio.run(require_hr(hr)).id, "uid-hr")
        with self.assertRaises(AppError) as ctx2:
            asyncio.run(require_student(hr))
        self.assertEqual(ctx2.exception.status_code, 403)
        self.assertEqual(ctx2.exception.code, "STUDENT_ROLE_REQUIRED")

    def test_fastapi_overrides_enforce_rbac_on_routes(self) -> None:
        student = UserProfile(
            id="uid-s", email="s@example.edu", role="student", full_name="Student User"
        )
        hr = UserProfile(
            id="uid-h", email="h@company.com", role="hr", full_name="HR User"
        )
        fake_db = FakeSupabaseDB()
        app.dependency_overrides[get_supabase_client] = lambda: fake_db

        app.dependency_overrides[get_current_user] = lambda: student
        ok_res = self.client.get("/api/v1/student/dashboard/summary")
        self.assertEqual(ok_res.status_code, 200)
        denied_res = self.client.get("/api/v1/hr/dashboard/summary")
        self.assertEqual(denied_res.status_code, 403)
        self.assertEqual(denied_res.json()["error"]["code"], "HR_ROLE_REQUIRED")

        # HR must not access student CV endpoints
        app.dependency_overrides[get_current_user] = lambda: hr
        app.dependency_overrides[get_storage_service] = lambda: FakeSupabaseStorage()
        hr_cv = self.client.get("/api/v1/student/cv")
        self.assertEqual(hr_cv.status_code, 403)
        self.assertEqual(hr_cv.json()["error"]["code"], "STUDENT_ROLE_REQUIRED")

    def test_hr_invite_validation_rejects_untrusted_signups(self) -> None:
        db = FakeSupabaseDB()
        with patch("app.services.auth_service.settings") as mock_settings:
            mock_settings.HR_INVITE_CODE = "TOP-SECRET-INVITE"
            mock_settings.hr_allowed_domains_list = ["acme.com"]

            with self.assertRaises(AppError) as ctx:
                asyncio.run(_validate_hr_authorization(db, "user@gmail.com", True, None))
            self.assertEqual(ctx.exception.status_code, 403)

            with self.assertRaises(AppError) as ctx2:
                asyncio.run(_validate_hr_authorization(db, "user@gmail.com", True, "WRONG"))
            self.assertEqual(ctx2.exception.status_code, 403)

            self.assertIsNone(
                asyncio.run(
                    _validate_hr_authorization(
                        db, "user@gmail.com", False, "TOP-SECRET-INVITE"
                    )
                )
            )

            with self.assertRaises(AppError) as ctx3:
                asyncio.run(_validate_hr_authorization(db, "hr@acme.com", False, None))
            self.assertEqual(ctx3.exception.status_code, 403)
            self.assertEqual(ctx3.exception.code, "HR_EMAIL_NOT_VERIFIED")

            self.assertIsNone(
                asyncio.run(_validate_hr_authorization(db, "hr@acme.com", True, None))
            )

    def test_profile_update_schema_excludes_role_and_validates_avatar(self) -> None:
        payload = UpdateProfileRequest(full_name="Updated Name", role="hr")  # type: ignore[call-arg]
        self.assertNotIn("role", payload.model_dump())

        with self.assertRaises(ValueError):
            UpdateProfileRequest(avatar_url="javascript:alert(1)")

    def test_app_check_enforced_rejects_missing_header(self) -> None:
        with patch("app.api.deps.settings") as mock_settings:
            mock_settings.APP_CHECK_ENFORCED = True
            res = self.client.get(
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer dummy.token"},
            )
            self.assertEqual(res.status_code, 401)
            self.assertEqual(res.json()["error"]["code"], "MISSING_APP_CHECK_TOKEN")

    def test_env_file_resolves_to_backend_directory(self) -> None:
        env_path = Path(str(Settings.model_config["env_file"])).resolve()
        self.assertEqual(env_path.parent.name, "backend")
        self.assertEqual(env_path.name, ".env")

    def test_supabase_headers_support_secret_and_legacy_keys(self) -> None:
        secret_headers = build_supabase_headers("sb_secret_mock_example")
        self.assertEqual(secret_headers["apikey"], "sb_secret_mock_example")
        self.assertNotIn("Authorization", secret_headers)

        legacy_headers = build_supabase_headers("eyJhbGciOiJIUzI1NiJ9.mock.sig")
        self.assertEqual(legacy_headers["apikey"], "eyJhbGciOiJIUzI1NiJ9.mock.sig")
        self.assertEqual(
            legacy_headers["Authorization"], "Bearer eyJhbGciOiJIUzI1NiJ9.mock.sig"
        )

    def test_cv_validation_and_ownership_checks(self) -> None:
        # Valid PDF header
        name, mime = validate_cv_file(
            filename="My Resume (Final).pdf",
            content_type="application/pdf",
            data=b"%PDF-1.7\nmock content",
        )
        self.assertEqual(mime, "application/pdf")
        self.assertTrue(name.endswith(".pdf"))

        # Spoofed PDF (HTML/text renamed to .pdf)
        with self.assertRaises(AppError) as ctx_sig:
            validate_cv_file(
                filename="evil.pdf",
                content_type="application/pdf",
                data=b"<html>not a pdf</html>",
            )
        self.assertEqual(ctx_sig.exception.code, "INVALID_FILE_SIGNATURE")

        # Disallowed extension
        with self.assertRaises(AppError) as ctx_ext:
            validate_cv_file(
                filename="script.exe",
                content_type="application/octet-stream",
                data=b"MZ",
            )
        self.assertEqual(ctx_ext.exception.code, "INVALID_FILE_TYPE")

        # Mismatched MIME type
        with self.assertRaises(AppError) as ctx_mime:
            validate_cv_file(
                filename="resume.pdf",
                content_type="image/png",
                data=b"%PDF-1.7",
            )
        self.assertEqual(ctx_mime.exception.code, "INVALID_MIME_TYPE")

        # Empty file
        with self.assertRaises(AppError) as ctx_empty:
            validate_cv_file(
                filename="resume.pdf",
                content_type="application/pdf",
                data=b"",
            )
        self.assertEqual(ctx_empty.exception.code, "EMPTY_FILE")

        # Oversized file (>5 MB)
        with self.assertRaises(AppError) as ctx_big:
            validate_cv_file(
                filename="resume.pdf",
                content_type="application/pdf",
                data=b"%PDF-" + (b"0" * (5 * 1024 * 1024)),
            )
        self.assertEqual(ctx_big.exception.code, "FILE_TOO_LARGE")

        # Ownership & traversal checks
        assert_owner_path("users/uid-1/documents/abc-cv.pdf", "uid-1")
        with self.assertRaises(AppError):
            assert_owner_path("users/uid-2/documents/abc-cv.pdf", "uid-1")
        with self.assertRaises(AppError):
            assert_owner_path("users/uid-1/documents/../uid-2/cv.pdf", "uid-1")

    def test_mocked_cv_upload_persist_sign_delete_lifecycle(self) -> None:
        student = UserProfile(
            id="uid-alice",
            email="alice@university.edu",
            role="student",
            full_name="Alice Student",
        )
        fake_db = FakeSupabaseDB()
        fake_storage = FakeSupabaseStorage()

        app.dependency_overrides[get_current_user] = lambda: student
        app.dependency_overrides[get_supabase_client] = lambda: fake_db
        app.dependency_overrides[get_storage_service] = lambda: fake_storage

        # Initially empty
        res_empty = self.client.get("/api/v1/student/cv")
        self.assertEqual(res_empty.status_code, 200)
        self.assertIsNone(res_empty.json()["cv"])

        # Upload PDF
        res_up = self.client.post(
            "/api/v1/student/cv",
            files={"file": ("alice-cv.pdf", b"%PDF-1.7\nAlice CV", "application/pdf")},
        )
        self.assertEqual(res_up.status_code, 201)
        cv = res_up.json()["cv"]
        self.assertTrue(cv["storage_path"].startswith("users/uid-alice/documents/"))
        self.assertIn("signed_url", cv)
        self.assertEqual(cv["signed_url_expires_in"], 300)
        self.assertIn(cv["storage_path"], fake_storage.objects)
        self.assertEqual(
            fake_db.profiles["uid-alice"]["cv_storage_path"], cv["storage_path"]
        )

        # Dashboard reflects cv_uploaded=True and real profile completion (3 steps now: name, CV, skills)
        dash = self.client.get("/api/v1/student/dashboard/summary")
        dash_body = dash.json()
        self.assertTrue(dash_body["stats"]["cv_uploaded"])
        self.assertTrue(dash_body["cv"]["uploaded"])
        self.assertEqual(dash_body["cv"]["filename"], "alice-cv.pdf")
        self.assertEqual(dash_body["profile_completion"]["completed_steps"], 2)
        self.assertEqual(dash_body["profile_completion"]["total_steps"], 3)

        # Retrieve after "page refresh"
        res_get = self.client.get("/api/v1/student/cv")
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.json()["cv"]["storage_path"], cv["storage_path"])

        # Issue fresh signed URL
        res_sign = self.client.get("/api/v1/student/cv/signed-url")
        self.assertEqual(res_sign.status_code, 200)
        self.assertIn("mock-short-lived", res_sign.json()["signed_url"])

        # Delete CV removes from storage and clears DB metadata
        res_del = self.client.delete("/api/v1/student/cv")
        self.assertEqual(res_del.status_code, 200)
        self.assertNotIn(cv["storage_path"], fake_storage.objects)
        self.assertIsNone(fake_db.profiles["uid-alice"]["cv_storage_path"])

    def test_cv_upload_rolls_back_storage_on_db_failure(self) -> None:
        student = UserProfile(
            id="uid-bob",
            email="bob@university.edu",
            role="student",
            full_name="Bob Student",
        )
        failing_db = FakeSupabaseDB(fail_upsert=True)
        fake_storage = FakeSupabaseStorage()

        app.dependency_overrides[get_current_user] = lambda: student
        app.dependency_overrides[get_supabase_client] = lambda: failing_db
        app.dependency_overrides[get_storage_service] = lambda: fake_storage

        res = self.client.post(
            "/api/v1/student/cv",
            files={"file": ("bob-cv.pdf", b"%PDF-1.7\nBob CV", "application/pdf")},
        )
        self.assertEqual(res.status_code, 502)
        self.assertEqual(len(fake_storage.objects), 0)
        self.assertEqual(len(fake_storage.deleted), 1)

    def test_firebase_admin_fails_gracefully_without_credentials(self) -> None:
        self.assertIsNone(init_firebase_admin())

    def test_firebase_admin_prefers_file_path_over_invalid_json_env(self) -> None:
        import json
        import tempfile
        from unittest.mock import MagicMock

        from app.core import security

        fake_sa = {
            "type": "service_account",
            "project_id": "skillproof-test",
            "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n",
            "client_email": "test@skillproof-test.iam.gserviceaccount.com",
        }

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as tmp:
            json.dump(fake_sa, tmp)
            tmp_path = Path(tmp.name)

        saved_app = security._firebase_app
        saved_ready = security._firebase_initialized_with_creds
        saved_err = security._firebase_init_error
        try:
            security._firebase_app = None
            security._firebase_initialized_with_creds = False
            security._firebase_init_error = None

            mock_app = MagicMock()
            with (
                patch.object(security, "settings") as mock_settings,
                patch.object(security.firebase_admin, "_apps", {}),
                patch.object(security.credentials, "Certificate") as mock_cert,
                patch.object(
                    security.firebase_admin, "initialize_app", return_value=mock_app
                ),
            ):
                mock_settings.FIREBASE_PROJECT_ID = "skillproof-test"
                mock_settings.FIREBASE_CREDENTIALS_JSON = "{"  # invalid multiline remnant
                mock_settings.resolve_firebase_credentials_path.return_value = tmp_path

                result = security.init_firebase_admin()
                self.assertIs(result, mock_app)
                mock_cert.assert_called_once_with(fake_sa)

            # Invalid JSON with no file path -> clear error, no crash, no secret leak
            security._firebase_app = None
            security._firebase_initialized_with_creds = False
            security._firebase_init_error = None
            with (
                patch.object(security, "settings") as mock_settings,
                patch.object(security.firebase_admin, "_apps", {}),
            ):
                mock_settings.FIREBASE_PROJECT_ID = "skillproof-test"
                mock_settings.FIREBASE_CREDENTIALS_JSON = "{secret-fragment"
                mock_settings.resolve_firebase_credentials_path.return_value = None

                result2 = security.init_firebase_admin()
                self.assertIsNone(result2)
                err = security.get_firebase_init_error() or ""
                self.assertIn("not valid single-line JSON", err)
                self.assertNotIn("secret-fragment", err)

            # Missing required service-account fields rejected cleanly
            bad_err = security._validate_service_account_dict(
                {"type": "service_account", "project_id": "x"},
                "FIREBASE_CREDENTIALS_PATH",
            )
            self.assertIsNotNone(bad_err)
            self.assertIn("private_key", bad_err or "")
        finally:
            security._firebase_app = saved_app
            security._firebase_initialized_with_creds = saved_ready
            security._firebase_init_error = saved_err
            tmp_path.unlink(missing_ok=True)

    def test_cors_preflight_allows_production_vercel_origin(self) -> None:
        origin = "https://skillproof-virid-kappa.vercel.app"
        res = self.client.options(
            "/api/v1/auth/me",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("access-control-allow-origin"), origin)
        self.assertEqual(res.headers.get("access-control-allow-credentials"), "true")

        allow_methods = {
            m.strip().upper()
            for m in (res.headers.get("access-control-allow-methods") or "").split(",")
        }
        for method in ("GET", "POST", "PATCH", "DELETE", "OPTIONS"):
            self.assertIn(method, allow_methods)

        allow_headers = {
            h.strip().lower()
            for h in (res.headers.get("access-control-allow-headers") or "").split(",")
        }
        for header in ("authorization", "content-type", "accept", "x-firebase-appcheck"):
            self.assertIn(header, allow_headers)

        # Disallowed origin must still be rejected
        bad = self.client.options(
            "/api/v1/auth/me",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIsNone(bad.headers.get("access-control-allow-origin"))

    def test_cors_origins_parsing_normalizes_and_rejects_wildcard(self) -> None:
        s1 = Settings(
            CORS_ORIGINS=' "https://skillproof-virid-kappa.vercel.app/" , *, http://localhost:5173/ '
        )
        self.assertIn("https://skillproof-virid-kappa.vercel.app", s1.cors_origins_list)
        self.assertIn("http://localhost:5173", s1.cors_origins_list)
        self.assertNotIn("*", s1.cors_origins_list)

        s2 = Settings(CORS_ORIGINS='["https://skillproof-virid-kappa.vercel.app/"]')
        self.assertEqual(s2.cors_origins_list, ["https://skillproof-virid-kappa.vercel.app"])


if __name__ == "__main__":
    unittest.main()
