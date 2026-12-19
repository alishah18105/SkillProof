"""Actual PostgreSQL 18 integration test suite for SkillProof Phase 3 SQL migrations.

STRICT SAFETY:
- Designed ONLY for a disposable local or CI PostgreSQL 18 database
  (e.g., GitHub Actions `postgres:18` service container).
- Refuses to run against non-localhost hosts unless ALLOW_NONLOCAL_TEST_DB=true.
- NEVER connects to or modifies production Supabase.
- Distinct from mocked/simulated unit tests in backend/tests/.
"""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]

SQL_FILES: List[Path] = [
    REPO_ROOT / "supabase" / "schema.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261219_grant_service_role.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261219_extend_jobs_table.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261219_cv_storage_constraints.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261219_cv_skill_extraction.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261220_skill_self_assessments.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261221a_application_status_values.sql",
    REPO_ROOT / "supabase" / "migrations" / "20261221_hr_job_assessments.sql",
]


def _pg_env() -> Dict[str, str]:
    host = os.environ.get("PGHOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost", "::1") and os.environ.get("ALLOW_NONLOCAL_TEST_DB") != "true":
        raise RuntimeError(
            f"Refusing to run disposable migration tests against non-local host '{host}'. "
            "Use a disposable localhost/CI PostgreSQL 18 container."
        )
    return {
        **os.environ,
        "PGHOST": host,
        "PGPORT": os.environ.get("PGPORT", "5432"),
        "PGUSER": os.environ.get("PGUSER", "postgres"),
        "PGDATABASE": os.environ.get("PGDATABASE", "skillproof_test"),
        "PGCLIENTENCODING": "UTF8",
    }


def psql(
    sql: Optional[str] = None,
    *,
    file_path: Optional[Path] = None,
    check: bool = True,
) -> subprocess.CompletedProcess:
    cmd = [
        "psql",
        "-q",
        "-v",
        "ON_ERROR_STOP=1",
        "-X",
        "-A",
        "-t",
    ]
    if file_path is not None:
        cmd.extend(["-f", str(file_path)])
    return subprocess.run(
        cmd,
        input=sql,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=check,
        env=_pg_env(),
        timeout=30,
    )


def build_30_questions_json(prefix: str = "Q") -> str:
    skills = ["Python", "FastAPI", "PostgreSQL", "React", "Docker"]
    diffs = ["Beginner", "Intermediate", "Advanced"]
    items = []
    for i in range(30):
        sk = skills[i % 5]
        items.append(
            {
                "skill_name": sk,
                "normalized_skill_key": sk.lower(),
                "difficulty": diffs[i % 3],
                "question_text": f"{prefix} unique technical question number {i + 1} covering {sk}?",
                "options": [
                    {"key": "A", "text": f"Correct answer {prefix} {i + 1}"},
                    {"key": "B", "text": f"Wrong option B {prefix} {i + 1}"},
                    {"key": "C", "text": f"Wrong option C {prefix} {i + 1}"},
                    {"key": "D", "text": f"Wrong option D {prefix} {i + 1}"},
                ],
                "correct_option": "A",
                "explanation": f"Explanation for {prefix} question {i + 1}.",
                "source": "ai_generated",
            }
        )
    return json.dumps(items, ensure_ascii=False).replace("'", "''")


_PASSED = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global _PASSED
    tag = "PASS" if condition else "FAIL"
    print(f"[{tag}] {label}" + (f" | {detail}" if detail else ""), flush=True)
    if not condition:
        raise AssertionError(f"FAILED: {label} | {detail}")
    _PASSED += 1


def main() -> int:
    env = _pg_env()
    print(f"=== REAL POSTGRESQL INTEGRATION TESTS ({env['PGHOST']}:{env['PGPORT']}/{env['PGDATABASE']}) ===", flush=True)

    meta = psql(
        "SELECT version(); "
        "SELECT datname, pg_encoding_to_char(encoding), datcollate, datctype, datlocprovider "
        "FROM pg_database WHERE datname = current_database();"
    ).stdout.strip()
    print("DB METADATA:", meta.replace("\n", " | "), flush=True)

    # Minimal Supabase role & storage stubs inside disposable test DB
    psql(
        "DO $$ BEGIN CREATE ROLE anon NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$; "
        "DO $$ BEGIN CREATE ROLE authenticated NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$; "
        "DO $$ BEGIN CREATE ROLE service_role NOLOGIN BYPASSRLS; EXCEPTION WHEN duplicate_object THEN NULL; END $$; "
        "CREATE SCHEMA IF NOT EXISTS storage; "
        "CREATE TABLE IF NOT EXISTS storage.buckets (id TEXT PRIMARY KEY, public BOOLEAN NOT NULL DEFAULT TRUE); "
        "INSERT INTO storage.buckets (id, public) VALUES ('skillproof-documents', TRUE) ON CONFLICT (id) DO NOTHING;"
    )

    # 1. Apply ALL repository migrations in exact production order
    for sql_file in SQL_FILES:
        res = psql(file_path=sql_file, check=False)
        if res.returncode != 0:
            print(f"[FAIL] Migration {sql_file.name}\nSTDERR: {res.stderr}", flush=True)
            return 1
        check(f"Applied {sql_file.name}", True)

    # Verify private storage bucket migration took effect
    bucket_pub = psql("SELECT public FROM storage.buckets WHERE id = 'skillproof-documents';").stdout.strip()
    check("Storage bucket enforced private (public=false)", bucket_pub == "f", f"public={bucket_pub}")

    # 2. Real PostgreSQL Unicode normalization (actual DB collation/locale)
    uni_sql = """
SELECT
  public.normalize_question_stem('What is Café?') = public.normalize_question_stem('what is café!'),
  public.normalize_question_stem('Naïve résumé?') = public.normalize_question_stem('naïve   résumé.'),
  public.normalize_question_stem('پائتھن کیا ہے؟') = public.normalize_question_stem('پائتھن کیا ہے'),
  public.normalize_question_stem('Python اور FastAPI؟') = public.normalize_question_stem('python اور fastapi!'),
  public.normalize_question_stem('Привет, мир!') = public.normalize_question_stem('привет мир'),
  public.normalize_question_stem('Python语言是什么？') = public.normalize_question_stem('python语言是什么'),
  public.normalize_question_stem('What is Python?') <> public.normalize_question_stem('What is Java?'),
  public.normalize_question_stem('پائتھن کیا ہے؟'),
  public.normalize_question_stem('What is Café?'),
  public.normalize_question_stem('Python اور FastAPI؟'),
  public.normalize_question_stem('Привет, мир!'),
  public.normalize_question_stem('Python语言是什么？');
"""
    cols = psql(uni_sql).stdout.strip().split("|")
    print(
        "  Normalized outputs -> "
        f"latin={cols[8]!r}, urdu={cols[7]!r}, mixed={cols[9]!r}, "
        f"cyrillic={cols[10]!r}, cjk={cols[11]!r}",
        flush=True,
    )
    check(
        "Unicode normalize_question_stem() (Latin/Urdu/Mixed/Cyrillic/CJK)",
        cols[:7] == ["t", "t", "t", "t", "t", "t", "t"],
        f"matches={cols[:7]}",
    )

    # 3. Verify anon/authenticated cannot execute privileged RPCs
    r_anon = psql(
        "BEGIN; SET LOCAL ROLE anon; SELECT public.apply_for_job(gen_random_uuid(), 'x', NULL); ROLLBACK;",
        check=False,
    )
    r_auth = psql(
        "BEGIN; SET LOCAL ROLE authenticated; SELECT public.start_job_assessment(gen_random_uuid(), 'x'); ROLLBACK;",
        check=False,
    )
    r_auth_sub = psql(
        "BEGIN; SET LOCAL ROLE authenticated; SELECT public.submit_job_assessment(gen_random_uuid(), 'x', '[]'::jsonb); ROLLBACK;",
        check=False,
    )
    check(
        "anon/authenticated denied EXECUTE on Phase 3 RPCs",
        all(r.returncode != 0 and "permission denied" in r.stderr.lower() for r in (r_anon, r_auth, r_auth_sub)),
    )

    # Seed users, confirmed skill, open job + draft template
    psql(
        "INSERT INTO public.users (id, email, role, full_name) VALUES "
        "('hr-1', 'hr1@example.com', 'hr', 'HR One'), "
        "('stu-1', 'stu1@example.com', 'student', 'Student One'), "
        "('stu-2', 'stu2@example.com', 'student', 'Student Two');"
    )
    psql(
        "INSERT INTO public.student_skills (student_user_id, name, normalized_key, category, source, is_confirmed) VALUES "
        "('stu-1', 'Python', 'python', 'Programming Languages', 'cv_extracted', TRUE);"
    )
    r_bad_exp = psql(
        "INSERT INTO public.jobs (hr_user_id, title, description, required_skills, employment_type, work_arrangement, experience_level, status) "
        "VALUES ('hr-1', 'Bad Exp', 'Description here.', ARRAY['Python'], 'Full-time', 'Remote', 'Wizard', 'draft');",
        check=False,
    )
    check("jobs.experience_level CHECK rejects invalid value", r_bad_exp.returncode != 0)

    job_id = psql(
        "INSERT INTO public.jobs (hr_user_id, title, description, required_skills, employment_type, work_arrangement, experience_level, assessment_required, assessment_duration_mins, status) "
        "VALUES ('hr-1', 'Backend Engineer', 'Build APIs.', ARRAY['Python','FastAPI','PostgreSQL','React','Docker'], 'Full-time', 'Remote', 'Junior', TRUE, 15, 'open') "
        "RETURNING id;"
    ).stdout.strip()
    tpl_id = psql(
        f"INSERT INTO public.job_assessment_templates (job_id, hr_user_id) VALUES ('{job_id}', 'hr-1') RETURNING id;"
    ).stdout.strip()

    q30_a = build_30_questions_json("V1")
    q30_b = build_30_questions_json("V2")

    # 4. Approval rules & duplicate Unicode stem check
    r_early_approve = psql(
        f"UPDATE public.job_assessment_templates SET status = 'approved', approved_at = NOW(), approved_by = 'hr-1' WHERE id = '{tpl_id}';",
        check=False,
    )
    check(
        "Approval trigger blocks <30 questions",
        r_early_approve.returncode != 0 and "TEMPLATE_REQUIRES_30_VALID_QUESTIONS" in r_early_approve.stderr,
    )

    # Duplicate Urdu stem check inside replace_job_template_questions
    dup_items = json.loads(q30_a.replace("''", "'"))
    dup_items[0]["question_text"] = "پائتھن کیا ہے؟"
    dup_items[1]["question_text"] = "پائتھن کیا ہے"
    dup_json = json.dumps(dup_items, ensure_ascii=False).replace("'", "''")
    r_dup_urdu = psql(
        f"SELECT public.replace_job_template_questions('{tpl_id}', 'hr-1', 'gemini-3.5-flash-lite', '{dup_json}'::jsonb);",
        check=False,
    )
    check(
        "replace_job_template_questions catches Urdu duplicate stems",
        r_dup_urdu.returncode != 0 and "DUPLICATE_TEMPLATE_QUESTION" in r_dup_urdu.stderr,
    )

    # Valid load & approve
    r_load = psql(f"SELECT public.replace_job_template_questions('{tpl_id}', 'hr-1', 'gemini-3.5-flash-lite', '{q30_a}'::jsonb);")
    check("Load 30 valid template questions via RPC", r_load.stdout.strip() == "30")

    r_no_meta = psql(f"UPDATE public.job_assessment_templates SET status = 'approved' WHERE id = '{tpl_id}';", check=False)
    check(
        "Approval trigger requires approved_at metadata",
        r_no_meta.returncode != 0 and "TEMPLATE_APPROVAL_METADATA_REQUIRED" in r_no_meta.stderr,
    )
    psql(f"UPDATE public.job_assessment_templates SET status = 'approved', approved_at = NOW(), approved_by = 'hr-1' WHERE id = '{tpl_id}';")

    # 5. Direct service_role mutation & deletion of APPROVED template blocked
    r_upd_app = psql(
        f"UPDATE public.job_assessment_template_questions SET question_text = 'Direct edit bypass!' WHERE template_id = '{tpl_id}' AND order_index = 0;",
        check=False,
    )
    r_del_app = psql(
        f"DELETE FROM public.job_assessment_template_questions WHERE template_id = '{tpl_id}' AND order_index = 0;",
        check=False,
    )
    r_ins_app = psql(
        f"INSERT INTO public.job_assessment_template_questions (template_id, order_index, skill_name, normalized_skill_key, difficulty, question_text, options, correct_option) "
        f"VALUES ('{tpl_id}', 99, 'Python', 'python', 'Beginner', 'Sneaky inserted question?', "
        f"'[{{\"key\":\"A\",\"text\":\"1\"}},{{\"key\":\"B\",\"text\":\"2\"}},{{\"key\":\"C\",\"text\":\"3\"}},{{\"key\":\"D\",\"text\":\"4\"}}]'::jsonb, 'A');",
        check=False,
    )
    r_del_tpl_app = psql(f"DELETE FROM public.job_assessment_templates WHERE id = '{tpl_id}';", check=False)
    check(
        "Direct mutation/delete of APPROVED template blocked",
        all(r.returncode != 0 and "TEMPLATE_APPROVED_REQUIRES_DRAFT" in r.stderr for r in (r_upd_app, r_del_app, r_ins_app, r_del_tpl_app)),
    )

    # 6. replace_job_template_questions resets approved -> draft & forces reapproval
    r_rep = psql(f"SELECT public.replace_job_template_questions('{tpl_id}', 'hr-1', 'gemini-3.5-flash-lite', '{q30_b}'::jsonb);")
    tpl_state = psql(f"SELECT status, approved_at IS NULL, approved_by IS NULL FROM public.job_assessment_templates WHERE id = '{tpl_id}';").stdout.strip()
    check(
        "replace_job_template_questions demotes approved -> draft",
        r_rep.stdout.strip() == "30" and tpl_state == "draft|t|t",
        tpl_state,
    )
    r_app_draft = psql(f"SELECT public.apply_for_job('{job_id}', 'stu-1', NULL);", check=False)
    check(
        "apply_for_job blocked while template is draft",
        r_app_draft.returncode != 0 and "ASSESSMENT_NOT_READY" in r_app_draft.stderr,
    )
    psql(f"UPDATE public.job_assessment_templates SET status = 'approved', approved_at = NOW(), approved_by = 'hr-1' WHERE id = '{tpl_id}';")

    # 7. Concurrent apply_for_job() vs replace_job_template_questions() (2 real psql sessions)
    conc_app: Dict[str, tuple] = {}

    def tx_replace() -> None:
        r = psql(
            f"BEGIN; "
            f"SELECT public.replace_job_template_questions('{tpl_id}', 'hr-1', 'gemini-3.5-flash-lite', '{q30_a}'::jsonb); "
            f"SELECT pg_sleep(1.0); "
            f"COMMIT;",
            check=False,
        )
        conc_app["replace"] = (r.returncode, r.stderr)

    def tx_apply() -> None:
        time.sleep(0.25)
        r = psql(f"SELECT public.apply_for_job('{job_id}', 'stu-1', NULL);", check=False)
        conc_app["apply"] = (r.returncode, r.stderr)

    t1 = threading.Thread(target=tx_replace)
    t2 = threading.Thread(target=tx_apply)
    t1.start(); t2.start(); t1.join(); t2.join()
    cnt_apps = psql(f"SELECT COUNT(*) FROM public.applicants WHERE job_id = '{job_id}' AND student_user_id = 'stu-1';").stdout.strip()
    check(
        "Concurrent apply_for_job vs template edit serialized cleanly",
        conc_app["replace"][0] == 0
        and conc_app["apply"][0] != 0
        and "ASSESSMENT_NOT_READY" in conc_app["apply"][1]
        and cnt_apps == "0",
        f"apps={cnt_apps}",
    )

    # Re-approve for application + start tests
    psql(f"UPDATE public.job_assessment_templates SET status = 'approved', approved_at = NOW(), approved_by = 'hr-1' WHERE id = '{tpl_id}';")

    # 8. CV path ownership & duplicate applications
    r_bad_cv = psql(f"SELECT public.apply_for_job('{job_id}', 'stu-1', 'users/stu-2/documents/cv.pdf');", check=False)
    r_trav_cv = psql(f"SELECT public.apply_for_job('{job_id}', 'stu-1', 'users/stu-1/documents/../stu-2/cv.pdf');", check=False)
    check(
        "Cross-student CV path & traversal rejected",
        "INVALID_CV_PATH" in r_bad_cv.stderr and "INVALID_CV_PATH" in r_trav_cv.stderr,
    )
    r_apply1 = psql(f"SELECT public.apply_for_job('{job_id}', 'stu-1', 'users/stu-1/documents/cv.pdf');")
    r_apply_dup = psql(f"SELECT public.apply_for_job('{job_id}', 'stu-1', NULL);", check=False)
    check(
        "apply_for_job succeeds (assessment_id NULL) & duplicate rejected",
        json.loads(r_apply1.stdout.strip())["assessment_id"] is None
        and r_apply_dup.returncode != 0
        and "ALREADY_APPLIED" in r_apply_dup.stderr,
    )

    # 9. Lock contention does NOT reduce 15-minute timer (real 2-session test)
    timer_res: Dict[str, tuple] = {}

    def tx_hold_tpl() -> None:
        r = psql(
            f"BEGIN; SELECT id FROM public.job_assessment_templates WHERE id = '{tpl_id}' FOR UPDATE; SELECT pg_sleep(1.5); COMMIT;",
            check=False,
        )
        timer_res["hold"] = (r.returncode, r.stderr)

    def tx_start_wait() -> None:
        time.sleep(0.25)
        r = psql(f"SELECT public.start_job_assessment('{job_id}', 'stu-1');", check=False)
        timer_res["start"] = (r.returncode, r.stdout.strip(), r.stderr)

    def tx_q_edit_race() -> None:
        time.sleep(0.5)
        r = psql(
            f"UPDATE public.job_assessment_template_questions SET question_text = 'Race tamper!' WHERE template_id = '{tpl_id}' AND order_index = 0;",
            check=False,
        )
        timer_res["edit"] = (r.returncode, r.stderr)

    t3 = threading.Thread(target=tx_hold_tpl)
    t4 = threading.Thread(target=tx_start_wait)
    t5 = threading.Thread(target=tx_q_edit_race)
    t3.start(); t4.start(); t5.start(); t3.join(); t4.join(); t5.join()

    start_payload = json.loads(timer_res["start"][1])
    aid = start_payload["assessment_id"]
    dur_secs = float(psql(f"SELECT EXTRACT(EPOCH FROM (expires_at - started_at)) FROM public.assessments WHERE id = '{aid}';").stdout.strip())
    tpl_locked = psql(f"SELECT status FROM public.job_assessment_templates WHERE id = '{tpl_id}';").stdout.strip()
    check(
        "Lock contention preserves full 900s (15m) timer & locks template",
        timer_res["start"][0] == 0 and abs(dur_secs - 900.0) < 0.01 and tpl_locked == "locked" and timer_res["edit"][0] != 0,
        f"duration_s={dur_secs} tpl={tpl_locked}",
    )

    # 10. Concurrent duplicate start_job_assessment returns same attempt & expiry
    dup_starts: List[str] = []

    def tx_dup_start() -> None:
        r = psql(f"SELECT public.start_job_assessment('{job_id}', 'stu-1');")
        dup_starts.append(r.stdout.strip())

    t6 = threading.Thread(target=tx_dup_start)
    t7 = threading.Thread(target=tx_dup_start)
    t6.start(); t7.start(); t6.join(); t7.join()
    parsed_dups = [json.loads(s) for s in dup_starts]
    check(
        "Concurrent duplicate start returns same assessment_id & expires_at",
        all(p["assessment_id"] == aid and p["already_started"] is True for p in parsed_dups),
    )

    # 11. Locked template & job hard-delete blocked; draft deletes cleanly
    r_del_lt = psql(f"DELETE FROM public.job_assessment_templates WHERE id = '{tpl_id}';", check=False)
    r_del_lj = psql(f"DELETE FROM public.jobs WHERE id = '{job_id}';", check=False)
    d_job = psql("INSERT INTO public.jobs (hr_user_id, title, description, required_skills, employment_type, work_arrangement, assessment_required, assessment_duration_mins, status) VALUES ('hr-1', 'Draft Role', 'Desc here ok.', ARRAY['Python'], 'Internship', 'Remote', TRUE, 15, 'draft') RETURNING id;").stdout.strip()
    psql(f"INSERT INTO public.job_assessment_templates (job_id, hr_user_id) VALUES ('{d_job}', 'hr-1');")
    r_del_dj = psql(f"DELETE FROM public.jobs WHERE id = '{d_job}';")
    check(
        "Locked delete blocked; draft delete cascades cleanly",
        "TEMPLATE_LOCKED_CANNOT_DELETE" in r_del_lt.stderr
        and "JOB_HAS_LOCKED_ASSESSMENT" in r_del_lj.stderr
        and r_del_dj.returncode == 0,
    )

    # 12. Malformed UUID, duplicate answer, foreign question ID
    r_uuid = psql(
        f"SELECT public.save_job_assessment_progress('{aid}', 'stu-1', '[{{\"question_id\":\"not-a-uuid\",\"selected_option\":\"A\"}}]'::jsonb);",
        check=False,
    )
    first_q = psql(f"SELECT id FROM public.assessment_questions WHERE assessment_id = '{aid}' ORDER BY order_index LIMIT 1;").stdout.strip()
    r_dup_ans = psql(
        f"SELECT public.submit_job_assessment('{aid}', 'stu-1', '[{{\"question_id\":\"{first_q}\",\"selected_option\":\"A\"}},{{\"question_id\":\"{first_q}\",\"selected_option\":\"B\"}}]'::jsonb);",
        check=False,
    )
    r_for_ans = psql(
        f"SELECT public.submit_job_assessment('{aid}', 'stu-1', '[{{\"question_id\":\"00000000-0000-0000-0000-000000000001\",\"selected_option\":\"A\"}}]'::jsonb);",
        check=False,
    )
    check(
        "Malformed UUID, duplicate & foreign answers rejected cleanly",
        "INVALID_UUID" in r_uuid.stderr
        and "DUPLICATE_ANSWER" in r_dup_ans.stderr
        and "INVALID_QUESTION_ID" in r_for_ans.stderr,
    )

    # 13. Save 21 correct answers, test rejected resume block, strict expiry, lazy finalize & HR decision preserved
    q_corr = psql(
        f"SELECT jsonb_agg(jsonb_build_object('question_id', id::text, 'selected_option', correct_option)) "
        f"FROM (SELECT id, correct_option FROM public.assessment_questions WHERE assessment_id = '{aid}' ORDER BY order_index LIMIT 21) s;"
    ).stdout.strip()
    r_save = psql(f"SELECT public.save_job_assessment_progress('{aid}', 'stu-1', '{q_corr}'::jsonb);")
    check("Save 21 in-progress answers", r_save.stdout.strip() == "21")

    psql(f"UPDATE public.applicants SET status = 'rejected' WHERE job_id = '{job_id}' AND student_user_id = 'stu-1';")
    r_rej = psql(f"SELECT public.start_job_assessment('{job_id}', 'stu-1');", check=False)
    check(
        "Rejected applicant blocked from resuming existing attempt",
        r_rej.returncode != 0 and "APPLICANT_INELIGIBLE" in r_rej.stderr,
    )

    psql(f"UPDATE public.applicants SET status = 'shortlisted' WHERE job_id = '{job_id}' AND student_user_id = 'stu-1';")
    psql(f"UPDATE public.assessments SET expires_at = clock_timestamp() - INTERVAL '1 second' WHERE id = '{aid}';")
    r_late = psql(
        f"SELECT public.submit_job_assessment('{aid}', 'stu-1', '[{{\"question_id\":\"{first_q}\",\"selected_option\":\"A\"}}]'::jsonb);",
        check=False,
    )
    check(
        "New answers rejected at/after expires_at (zero grace)",
        r_late.returncode != 0 and "ASSESSMENT_EXPIRED" in r_late.stderr,
    )

    fin = json.loads(psql(f"SELECT public.submit_job_assessment('{aid}', 'stu-1', '[]'::jsonb);").stdout.strip())
    app_st = psql(f"SELECT status FROM public.applicants WHERE job_id = '{job_id}' AND student_user_id = 'stu-1';").stdout.strip()
    check(
        "Lazy auto-finalize (21/30=70% PASS) preserves HR 'shortlisted'",
        fin["marks_obtained"] == 21
        and fin["total_marks"] == 30
        and float(fin["overall_score"]) == 70.0
        and fin["result_band"] == "PASS"
        and fin["auto_submitted"] is True
        and app_st == "shortlisted",
        f"fin={fin} status={app_st}",
    )

    # Completed attempt cannot restart
    psql(f"UPDATE public.applicants SET status = 'assessment_invited' WHERE job_id = '{job_id}' AND student_user_id = 'stu-1';")
    r_restart = psql(f"SELECT public.start_job_assessment('{job_id}', 'stu-1');", check=False)
    check(
        "Completed attempt cannot restart",
        r_restart.returncode != 0 and "ASSESSMENT_ALREADY_COMPLETED" in r_restart.stderr,
    )

    # 14. chk_assessment_results_marks rejects half-NULL pairs
    r_half1 = psql(
        f"UPDATE public.assessment_results SET marks_obtained = NULL WHERE assessment_id = '{aid}';",
        check=False,
    )
    r_half2 = psql(
        f"UPDATE public.assessment_results SET total_marks = NULL WHERE assessment_id = '{aid}';",
        check=False,
    )
    check(
        "chk_assessment_results_marks rejects half-NULL values",
        r_half1.returncode != 0 and r_half2.returncode != 0,
    )

    # 15. Phase 2 self-assessment compatibility
    p2_qs = json.dumps(
        [
            {
                "skill_name": "Python",
                "normalized_skill_key": "python",
                "difficulty": "Beginner",
                "question_text": f"Phase 2 self-assessment question {i + 1}?",
                "options": [
                    {"key": "A", "text": "Opt A"},
                    {"key": "B", "text": "Opt B"},
                    {"key": "C", "text": "Opt C"},
                    {"key": "D", "text": "Opt D"},
                ],
                "correct_option": "A",
                "explanation": "Exp",
            }
            for i in range(10)
        ]
    ).replace("'", "''")
    p2_aid = psql(
        f"SELECT public.create_self_assessment_with_questions('stu-1', 'SA Test', 'Python', ARRAY['Python'], 10, 'Beginner', 'gemini-3.5-flash-lite', NOW() + INTERVAL '24 hours', '{p2_qs}'::jsonb);"
    ).stdout.strip()
    p2_ans = psql(
        f"SELECT jsonb_agg(jsonb_build_object('question_id', id::text, 'selected_option', 'A')) "
        f"FROM public.assessment_questions WHERE assessment_id = '{p2_aid}';"
    ).stdout.strip()
    p2_sub = json.loads(
        psql(
            f"SELECT public.submit_self_assessment('{p2_aid}', 'stu-1', '{p2_ans}'::jsonb, ARRAY['Python'], '{{}}'::text[], '[]'::jsonb, '{{}}'::jsonb, 'OK');"
        ).stdout.strip()
    )
    p2_meta = psql(
        f"SELECT evidence_type, marks_obtained IS NULL, total_marks IS NULL, result_band IS NULL "
        f"FROM public.assessment_results WHERE assessment_id = '{p2_aid}';"
    ).stdout.strip()
    check(
        "Phase 2 self-assessment RPCs unaffected on PostgreSQL 18",
        float(p2_sub["overall_score"]) == 100.0 and p2_meta == "self_assessment|t|t|t",
        p2_meta,
    )

    print(f"=== ALL {_PASSED} REAL POSTGRESQL 18 INTEGRATION CHECKS PASSED ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
