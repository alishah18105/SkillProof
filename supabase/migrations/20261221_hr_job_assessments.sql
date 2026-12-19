-- ============================================================================
-- SkillProof — Phase 3: HR Job-Based AI Assessments & Applicant Evaluation
-- ============================================================================
-- Run AFTER 20261221a_application_status_values.sql in the Supabase SQL Editor.
--
-- Security, Timing & Integrity Design:
-- - Purely additive migration: preserves all Phase 1 (jobs, CVs, skills) and
--   Phase 2 (student self-assessments) tables, RPCs, and live rows.
-- - Does NOT modify existing open job 'Python Developer Intern' or existing
--   Phase 2 self-assessment records.
-- - Wall-clock timing via clock_timestamp() AFTER acquiring row locks so lock
--   contention never eats into a student's 15-minute duration.
-- - ZERO grace period: at or after expires_at, save and non-empty submit
--   payloads are rejected with ASSESSMENT_EXPIRED. Lazy auto-finalization
--   passes p_answers = '[]'::jsonb and grades ONLY previously saved answers.
-- - start_job_assessment() checks applicant eligibility BEFORE returning any
--   existing attempt, separates completed/expired attempts cleanly from
--   resumable in_progress attempts, reads the approved template's 30 questions
--   directly inside the transaction, shuffles question & option order, and
--   locks the template atomically on the first attempt.
-- - Safe deletion policy: draft/unattempted jobs & templates cascade cleanly;
--   jobs/templates with locked assessments (real student attempts) block hard
--   deletion with explicit errors so HR closes/archives them instead.
-- - Unicode-aware question-stem deduplication via PostgreSQL UTF-8 POSIX
--   character class [:alnum:] (compatible with PostgreSQL ARE regex engine).
-- - Safe UUID parsing helper converts malformed UUIDs to controlled 22023
--   INVALID_UUID errors instead of raw PostgreSQL cast errors.
-- - Defense-in-depth CV path ownership check inside apply_for_job() alongside
--   backend assert_owner_path() enforcement.
-- - All RPCs are SECURITY INVOKER, revoked from PUBLIC/anon/authenticated,
--   and granted exclusively to service_role (backend derives Firebase UIDs
--   strictly from verified tokens, never client bodies).
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. Shared Pure / Controlled Validation Helpers
-- ----------------------------------------------------------------------------

-- 0a. Unicode-aware question stem normalizer (uses UTF-8 POSIX [:alnum:],
--     NOT PCRE \p{L} which PostgreSQL ARE regex rejects).
CREATE OR REPLACE FUNCTION public.normalize_question_stem(p_text TEXT)
RETURNS TEXT
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT LOWER(TRIM(REGEXP_REPLACE(COALESCE(p_text, ''), '[^[:alnum:]]+', ' ', 'g')));
$$;

-- 0b. Safe UUID parser returning controlled INVALID_UUID (22023) error
CREATE OR REPLACE FUNCTION public.safe_parse_uuid(p_raw TEXT, p_label TEXT DEFAULT 'id')
RETURNS UUID
LANGUAGE plpgsql
IMMUTABLE
AS $$
BEGIN
    IF p_raw IS NULL OR char_length(TRIM(p_raw)) = 0 THEN
        RAISE EXCEPTION 'INVALID_UUID' USING ERRCODE = '22023', DETAIL = p_label;
    END IF;
    RETURN TRIM(p_raw)::uuid;
EXCEPTION
    WHEN invalid_text_representation THEN
        RAISE EXCEPTION 'INVALID_UUID' USING ERRCODE = '22023', DETAIL = p_label;
END;
$$;

-- 0c. Immutable MCQ option-structure validator (DB-layer CHECK constraint)
CREATE OR REPLACE FUNCTION public.is_valid_mcq_options(p_options JSONB)
RETURNS BOOLEAN
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
    v_distinct_keys  INT;
    v_distinct_texts INT;
    v_invalid_count  INT;
BEGIN
    IF p_options IS NULL OR jsonb_typeof(p_options) <> 'array' OR jsonb_array_length(p_options) <> 4 THEN
        RETURN FALSE;
    END IF;

    SELECT
        COUNT(*) FILTER (
            WHERE jsonb_typeof(elem) <> 'object'
               OR NOT (elem ? 'key')
               OR NOT (elem ? 'text')
               OR jsonb_typeof(elem->'key') <> 'string'
               OR jsonb_typeof(elem->'text') <> 'string'
               OR elem->>'key' NOT IN ('A', 'B', 'C', 'D')
               OR char_length(TRIM(elem->>'text')) = 0
        ),
        COUNT(DISTINCT elem->>'key'),
        COUNT(DISTINCT LOWER(REGEXP_REPLACE(TRIM(elem->>'text'), '\s+', ' ', 'g')))
    INTO v_invalid_count, v_distinct_keys, v_distinct_texts
    FROM jsonb_array_elements(p_options) AS elem;

    RETURN v_invalid_count = 0 AND v_distinct_keys = 4 AND v_distinct_texts = 4;
END;
$$;

-- ----------------------------------------------------------------------------
-- 1. Additive column on public.jobs (optional experience level for Gemini)
-- ----------------------------------------------------------------------------
ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS experience_level TEXT;

DO $$ BEGIN
    ALTER TABLE public.jobs
        ADD CONSTRAINT chk_jobs_experience_level
        CHECK (
            experience_level IS NULL
            OR experience_level IN ('Entry / Intern', 'Junior', 'Mid-Level', 'Senior')
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- ----------------------------------------------------------------------------
-- 2. HR-Authored Job Assessment Templates (1-to-1 with public.jobs)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.job_assessment_templates (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id               UUID NOT NULL UNIQUE REFERENCES public.jobs(id) ON DELETE CASCADE,
    hr_user_id           TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    status               TEXT NOT NULL DEFAULT 'draft'
                         CHECK (status IN ('draft', 'approved', 'locked')),
    question_count       INT NOT NULL DEFAULT 30 CHECK (question_count = 30),
    duration_mins        INT NOT NULL DEFAULT 15 CHECK (duration_mins = 15),
    total_marks          INT NOT NULL DEFAULT 30 CHECK (total_marks = 30),
    pass_threshold       NUMERIC(5, 2) NOT NULL DEFAULT 70.00 CHECK (pass_threshold = 70.00),
    borderline_threshold NUMERIC(5, 2) NOT NULL DEFAULT 50.00 CHECK (borderline_threshold = 50.00),
    model_used           TEXT,
    approved_at          TIMESTAMPTZ,
    approved_by          TEXT REFERENCES public.users(id) ON DELETE SET NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_job_assessment_templates_hr
    ON public.job_assessment_templates (hr_user_id, status);

DROP TRIGGER IF EXISTS trg_job_assessment_templates_updated_at ON public.job_assessment_templates;
CREATE TRIGGER trg_job_assessment_templates_updated_at
    BEFORE UPDATE ON public.job_assessment_templates
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 3. Template Question Bank (HR-editable until first student attempt locks it)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.job_assessment_template_questions (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id          UUID NOT NULL REFERENCES public.job_assessment_templates(id) ON DELETE CASCADE,
    order_index          INT NOT NULL CHECK (order_index >= 0),
    skill_name           TEXT NOT NULL CHECK (char_length(TRIM(skill_name)) >= 1),
    normalized_skill_key TEXT NOT NULL CHECK (normalized_skill_key = LOWER(TRIM(normalized_skill_key))),
    difficulty           TEXT NOT NULL CHECK (difficulty IN ('Beginner', 'Intermediate', 'Advanced')),
    question_text        TEXT NOT NULL CHECK (char_length(TRIM(question_text)) >= 10),
    options              JSONB NOT NULL CHECK (public.is_valid_mcq_options(options)),
    correct_option       TEXT NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
    explanation          TEXT NOT NULL DEFAULT '',
    source               TEXT NOT NULL DEFAULT 'ai_generated'
                         CHECK (source IN ('ai_generated', 'ai_replaced', 'manual')),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (template_id, order_index)
);

CREATE INDEX IF NOT EXISTS idx_job_template_questions_template
    ON public.job_assessment_template_questions (template_id, order_index);

DROP TRIGGER IF EXISTS trg_job_assessment_template_questions_updated_at ON public.job_assessment_template_questions;
CREATE TRIGGER trg_job_assessment_template_questions_updated_at
    BEFORE UPDATE ON public.job_assessment_template_questions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 4. Template Approval, Locking & Safe Deletion Policy Triggers
--    (protects invariants even against direct service_role table writes)
-- ----------------------------------------------------------------------------

-- 4a. Block unlocking a locked template AND block approving without 30 valid MCQs
CREATE OR REPLACE FUNCTION public.enforce_template_status_rules()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_total INT := 0;
    v_valid INT := 0;
    v_dups  INT := 0;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.status = 'locked' AND NEW.status <> 'locked' THEN
        RAISE EXCEPTION 'TEMPLATE_LOCKED' USING ERRCODE = '22000';
    END IF;

    IF NEW.status IN ('approved', 'locked') AND (TG_OP = 'INSERT' OR OLD.status = 'draft') THEN
        IF NEW.approved_at IS NULL THEN
            RAISE EXCEPTION 'TEMPLATE_APPROVAL_METADATA_REQUIRED' USING ERRCODE = '22023';
        END IF;

        SELECT
            COUNT(*),
            COUNT(*) FILTER (
                WHERE public.is_valid_mcq_options(options)
                  AND correct_option IN ('A', 'B', 'C', 'D')
            ),
            COUNT(*) - COUNT(DISTINCT public.normalize_question_stem(question_text))
        INTO v_total, v_valid, v_dups
        FROM public.job_assessment_template_questions
        WHERE template_id = NEW.id;

        IF v_total <> 30 OR v_valid <> 30 THEN
            RAISE EXCEPTION 'TEMPLATE_REQUIRES_30_VALID_QUESTIONS' USING ERRCODE = '22023';
        END IF;

        IF v_dups > 0 THEN
            RAISE EXCEPTION 'DUPLICATE_TEMPLATE_QUESTION' USING ERRCODE = '22023';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_template_unlock ON public.job_assessment_templates;
DROP TRIGGER IF EXISTS trg_enforce_template_status_rules ON public.job_assessment_templates;
CREATE TRIGGER trg_enforce_template_status_rules
    BEFORE INSERT OR UPDATE ON public.job_assessment_templates
    FOR EACH ROW EXECUTE FUNCTION public.enforce_template_status_rules();

-- 4b. Safe deletion policy: block hard-deleting a locked template
--     (approved templates must be moved back to draft before deleting;
--      draft templates delete cleanly with cascade)
CREATE OR REPLACE FUNCTION public.prevent_locked_template_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status = 'locked' THEN
        RAISE EXCEPTION 'TEMPLATE_LOCKED_CANNOT_DELETE' USING ERRCODE = '22000';
    END IF;
    IF OLD.status <> 'draft' THEN
        RAISE EXCEPTION 'TEMPLATE_APPROVED_REQUIRES_DRAFT' USING ERRCODE = '22000';
    END IF;
    RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_locked_template_delete ON public.job_assessment_templates;
CREATE TRIGGER trg_prevent_locked_template_delete
    BEFORE DELETE ON public.job_assessment_templates
    FOR EACH ROW EXECUTE FUNCTION public.prevent_locked_template_delete();

-- 4c. Safe deletion policy: block hard-deleting a job with a locked assessment
--     (HR should close/archive the job to preserve applicant & score history)
CREATE OR REPLACE FUNCTION public.prevent_locked_job_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_has_locked BOOLEAN := FALSE;
BEGIN
    SELECT TRUE
    INTO v_has_locked
    FROM public.job_assessment_templates
    WHERE job_id = OLD.id
      AND status = 'locked'
    FOR UPDATE;

    IF FOUND THEN
        RAISE EXCEPTION 'JOB_HAS_LOCKED_ASSESSMENT' USING ERRCODE = '22000';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.assessments
        WHERE job_id = OLD.id
          AND assessment_type = 'job_assigned'
    ) THEN
        RAISE EXCEPTION 'JOB_HAS_ASSESSMENT_ATTEMPTS' USING ERRCODE = '22000';
    END IF;

    RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_locked_job_delete ON public.jobs;
CREATE TRIGGER trg_prevent_locked_job_delete
    BEFORE DELETE ON public.jobs
    FOR EACH ROW EXECUTE FUNCTION public.prevent_locked_job_delete();

-- 4d. Allow question INSERT/UPDATE/DELETE ONLY when parent template is 'draft'.
--     Locks parent template row FOR UPDATE (ascending UUID order on cross-
--     template UPDATE) so mutations serialize with apply_for_job() and
--     start_job_assessment(), and direct service_role writes cannot alter
--     approved or locked templates without reverting to draft & reapproval.
CREATE OR REPLACE FUNCTION public.prevent_locked_template_question_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_status_a TEXT;
    v_status_b TEXT;
    v_id_first UUID;
    v_id_last  UUID;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT status INTO v_status_a
        FROM public.job_assessment_templates
        WHERE id = NEW.template_id
        FOR UPDATE;

        IF v_status_a = 'locked' THEN
            RAISE EXCEPTION 'TEMPLATE_LOCKED' USING ERRCODE = '22000';
        END IF;
        IF v_status_a IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'TEMPLATE_APPROVED_REQUIRES_DRAFT' USING ERRCODE = '22000';
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        SELECT status INTO v_status_a
        FROM public.job_assessment_templates
        WHERE id = OLD.template_id
        FOR UPDATE;

        IF v_status_a = 'locked' THEN
            RAISE EXCEPTION 'TEMPLATE_LOCKED' USING ERRCODE = '22000';
        END IF;
        IF v_status_a IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'TEMPLATE_APPROVED_REQUIRES_DRAFT' USING ERRCODE = '22000';
        END IF;
        RETURN OLD;
    END IF;

    -- TG_OP = 'UPDATE'
    IF OLD.template_id = NEW.template_id THEN
        SELECT status INTO v_status_a
        FROM public.job_assessment_templates
        WHERE id = OLD.template_id
        FOR UPDATE;

        IF v_status_a = 'locked' THEN
            RAISE EXCEPTION 'TEMPLATE_LOCKED' USING ERRCODE = '22000';
        END IF;
        IF v_status_a IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'TEMPLATE_APPROVED_REQUIRES_DRAFT' USING ERRCODE = '22000';
        END IF;
    ELSE
        -- Lock in deterministic ascending UUID order to avoid deadlocks
        v_id_first := LEAST(OLD.template_id, NEW.template_id);
        v_id_last  := GREATEST(OLD.template_id, NEW.template_id);

        SELECT status INTO v_status_a
        FROM public.job_assessment_templates
        WHERE id = v_id_first
        FOR UPDATE;

        SELECT status INTO v_status_b
        FROM public.job_assessment_templates
        WHERE id = v_id_last
        FOR UPDATE;

        IF v_status_a = 'locked' OR v_status_b = 'locked' THEN
            RAISE EXCEPTION 'TEMPLATE_LOCKED' USING ERRCODE = '22000';
        END IF;
        IF v_status_a IS DISTINCT FROM 'draft' OR v_status_b IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'TEMPLATE_APPROVED_REQUIRES_DRAFT' USING ERRCODE = '22000';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_locked_template_q_mutation ON public.job_assessment_template_questions;
CREATE TRIGGER trg_prevent_locked_template_q_mutation
    BEFORE INSERT OR UPDATE OR DELETE ON public.job_assessment_template_questions
    FOR EACH ROW EXECUTE FUNCTION public.prevent_locked_template_question_mutation();

-- ----------------------------------------------------------------------------
-- 5. Additive extensions to public.applicants, public.assessments,
--    and public.assessment_results (preserves all Phase 2 live rows)
-- ----------------------------------------------------------------------------
ALTER TABLE public.applicants
    ADD COLUMN IF NOT EXISTS assessment_id UUID REFERENCES public.assessments(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS updated_by_hr_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_applicants_assessment_id
    ON public.applicants (assessment_id)
    WHERE assessment_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_applicants_job_status_applied
    ON public.applicants (job_id, status, applied_at DESC);

ALTER TABLE public.assessments
    ADD COLUMN IF NOT EXISTS template_id UUID REFERENCES public.job_assessment_templates(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS auto_submitted BOOLEAN NOT NULL DEFAULT FALSE;

-- Strictly enforce ONE job-assigned attempt per student per job
CREATE UNIQUE INDEX IF NOT EXISTS uq_assessments_one_job_attempt
    ON public.assessments (job_id, student_user_id)
    WHERE assessment_type = 'job_assigned' AND job_id IS NOT NULL;

ALTER TABLE public.assessment_results
    ADD COLUMN IF NOT EXISTS marks_obtained INT,
    ADD COLUMN IF NOT EXISTS total_marks INT,
    ADD COLUMN IF NOT EXISTS result_band TEXT;

DO $$ BEGIN
    ALTER TABLE public.assessment_results
        ADD CONSTRAINT chk_assessment_results_marks
        CHECK (
            (marks_obtained IS NULL AND total_marks IS NULL)
            OR (
                marks_obtained IS NOT NULL
                AND total_marks IS NOT NULL
                AND marks_obtained >= 0
                AND total_marks > 0
                AND marks_obtained <= total_marks
            )
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.assessment_results
        ADD CONSTRAINT chk_assessment_results_band
        CHECK (
            result_band IS NULL
            OR result_band IN ('PASS', 'BORDERLINE', 'FAIL')
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- ----------------------------------------------------------------------------
-- 6. Advisory Browser Integrity Events (separate from scores)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.assessment_integrity_events (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assessment_id   UUID NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    student_user_id TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    event_type      TEXT NOT NULL
                    CHECK (event_type IN ('tab_hidden', 'window_blur', 'fullscreen_exit', 'fullscreen_entered')),
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_integrity_events_assessment
    ON public.assessment_integrity_events (assessment_id, occurred_at ASC);

CREATE INDEX IF NOT EXISTS idx_integrity_events_student
    ON public.assessment_integrity_events (student_user_id);

-- ----------------------------------------------------------------------------
-- 7. Shared Answer Payload Validator Helper (used by save & submit RPCs)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.validate_answer_payload(
    p_assessment_id     UUID,
    p_answers           JSONB,
    p_require_non_empty BOOLEAN DEFAULT TRUE
)
RETURNS INT
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_len          INT;
    v_bad_struct   INT := 0;
    v_distinct_cnt INT := 0;
    v_elem         JSONB;
    v_qid          UUID;
    v_selected     TEXT;
    v_seen_qids    UUID[] := '{}'::uuid[];
BEGIN
    IF p_answers IS NULL THEN
        IF p_require_non_empty THEN
            RAISE EXCEPTION 'INVALID_ANSWERS_PAYLOAD' USING ERRCODE = '22023';
        END IF;
        RETURN 0;
    END IF;

    IF jsonb_typeof(p_answers) <> 'array' THEN
        RAISE EXCEPTION 'INVALID_ANSWERS_PAYLOAD' USING ERRCODE = '22023';
    END IF;

    v_len := jsonb_array_length(p_answers);
    IF v_len = 0 THEN
        IF p_require_non_empty THEN
            RAISE EXCEPTION 'INVALID_ANSWERS_PAYLOAD' USING ERRCODE = '22023';
        END IF;
        RETURN 0;
    END IF;

    SELECT COUNT(*)
    INTO v_bad_struct
    FROM jsonb_array_elements(p_answers) AS elem
    WHERE jsonb_typeof(elem) <> 'object'
       OR NOT (elem ? 'question_id')
       OR NOT (elem ? 'selected_option')
       OR jsonb_typeof(elem->'question_id') <> 'string'
       OR jsonb_typeof(elem->'selected_option') <> 'string';

    IF v_bad_struct > 0 THEN
        RAISE EXCEPTION 'INVALID_ANSWERS_PAYLOAD' USING ERRCODE = '22023';
    END IF;

    FOR v_elem IN SELECT * FROM jsonb_array_elements(p_answers)
    LOOP
        v_qid := public.safe_parse_uuid(v_elem->>'question_id', 'question_id');
        v_selected := UPPER(TRIM(v_elem->>'selected_option'));

        IF v_selected NOT IN ('A', 'B', 'C', 'D') THEN
            RAISE EXCEPTION 'INVALID_SELECTED_OPTION' USING ERRCODE = '22023';
        END IF;

        IF v_qid = ANY(v_seen_qids) THEN
            RAISE EXCEPTION 'DUPLICATE_ANSWER' USING ERRCODE = '22023';
        END IF;
        v_seen_qids := array_append(v_seen_qids, v_qid);

        IF NOT EXISTS (
            SELECT 1
            FROM public.assessment_questions
            WHERE id = v_qid
              AND assessment_id = p_assessment_id
        ) THEN
            RAISE EXCEPTION 'INVALID_QUESTION_ID' USING ERRCODE = '22023';
        END IF;
    END LOOP;

    v_distinct_cnt := COALESCE(array_length(v_seen_qids, 1), 0);
    IF v_distinct_cnt <> v_len THEN
        RAISE EXCEPTION 'DUPLICATE_ANSWER' USING ERRCODE = '22023';
    END IF;

    RETURN v_len;
END;
$$;

-- ----------------------------------------------------------------------------
-- 8. Transactional RPC: Replace unlocked template questions atomically
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.replace_job_template_questions(
    p_template_id UUID,
    p_hr_user_id  TEXT,
    p_model_used  TEXT,
    p_questions   JSONB
)
RETURNS INT
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_template  public.job_assessment_templates%ROWTYPE;
    v_q         JSONB;
    v_idx       INT := 0;
    v_dup_stems INT := 0;
BEGIN
    SELECT *
    INTO v_template
    FROM public.job_assessment_templates
    WHERE id = p_template_id
      AND hr_user_id = p_hr_user_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'TEMPLATE_NOT_FOUND' USING ERRCODE = 'P0002';
    END IF;

    IF v_template.status = 'locked' THEN
        RAISE EXCEPTION 'TEMPLATE_LOCKED' USING ERRCODE = '22000';
    END IF;

    IF p_questions IS NULL OR jsonb_typeof(p_questions) <> 'array' OR jsonb_array_length(p_questions) <> 30 THEN
        RAISE EXCEPTION 'INVALID_QUESTION_COUNT' USING ERRCODE = '22023';
    END IF;

    -- Unicode-aware duplicate stem check (UTF-8 POSIX [:alnum:])
    SELECT 30 - COUNT(DISTINCT public.normalize_question_stem(elem->>'question_text'))
    INTO v_dup_stems
    FROM jsonb_array_elements(p_questions) AS elem;

    IF v_dup_stems > 0 THEN
        RAISE EXCEPTION 'DUPLICATE_TEMPLATE_QUESTION' USING ERRCODE = '22023';
    END IF;

    -- Transition template to 'draft' BEFORE mutating child questions so the
    -- draft-only question-mutation trigger allows replacement atomically
    -- and HR must explicitly reapprove the revised template.
    UPDATE public.job_assessment_templates
    SET status = 'draft',
        model_used = p_model_used,
        approved_at = NULL,
        approved_by = NULL
    WHERE id = p_template_id;

    DELETE FROM public.job_assessment_template_questions
    WHERE template_id = p_template_id;

    FOR v_q IN SELECT * FROM jsonb_array_elements(p_questions)
    LOOP
        IF jsonb_typeof(v_q) <> 'object' THEN
            RAISE EXCEPTION 'INVALID_QUESTION_OBJECT' USING ERRCODE = '22023';
        END IF;

        IF NOT public.is_valid_mcq_options(v_q->'options') THEN
            RAISE EXCEPTION 'INVALID_MCQ_OPTIONS' USING ERRCODE = '22023';
        END IF;

        IF COALESCE(v_q->>'correct_option', '') NOT IN ('A', 'B', 'C', 'D') THEN
            RAISE EXCEPTION 'INVALID_CORRECT_OPTION' USING ERRCODE = '22023';
        END IF;

        IF COALESCE(v_q->>'difficulty', '') NOT IN ('Beginner', 'Intermediate', 'Advanced') THEN
            RAISE EXCEPTION 'INVALID_DIFFICULTY' USING ERRCODE = '22023';
        END IF;

        INSERT INTO public.job_assessment_template_questions (
            template_id,
            order_index,
            skill_name,
            normalized_skill_key,
            difficulty,
            question_text,
            options,
            correct_option,
            explanation,
            source
        )
        VALUES (
            p_template_id,
            v_idx,
            TRIM(v_q->>'skill_name'),
            LOWER(TRIM(v_q->>'normalized_skill_key')),
            v_q->>'difficulty',
            TRIM(v_q->>'question_text'),
            v_q->'options',
            v_q->>'correct_option',
            COALESCE(v_q->>'explanation', ''),
            COALESCE(v_q->>'source', 'ai_generated')
        );
        v_idx := v_idx + 1;
    END LOOP;

    RETURN v_idx;
END;
$$;

-- ----------------------------------------------------------------------------
-- 9. Transactional RPC: Apply for Job (creates applicant immediately;
--    validates CV path ownership defense-in-depth; does NOT consume attempt)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.apply_for_job(
    p_job_id          UUID,
    p_student_user_id TEXT,
    p_cv_storage_path TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_job         public.jobs%ROWTYPE;
    v_template    public.job_assessment_templates%ROWTYPE;
    v_q_count     INT := 0;
    v_valid_q     INT := 0;
    v_init_status public.application_status;
    v_applicant   public.applicants%ROWTYPE;
    v_cv_prefix   TEXT;
BEGIN
    -- Defense-in-depth CV storage path ownership check (backend also calls assert_owner_path)
    IF p_cv_storage_path IS NOT NULL THEN
        v_cv_prefix := 'users/' || p_student_user_id || '/documents/';
        IF position('..' IN p_cv_storage_path) > 0
           OR LEFT(p_cv_storage_path, char_length(v_cv_prefix)) <> v_cv_prefix THEN
            RAISE EXCEPTION 'INVALID_CV_PATH' USING ERRCODE = '42501';
        END IF;
    END IF;

    SELECT *
    INTO v_job
    FROM public.jobs
    WHERE id = p_job_id
    FOR SHARE;

    IF NOT FOUND OR v_job.status <> 'open' THEN
        RAISE EXCEPTION 'JOB_NOT_AVAILABLE' USING ERRCODE = 'P0002';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.applicants
        WHERE job_id = p_job_id
          AND student_user_id = p_student_user_id
    ) THEN
        RAISE EXCEPTION 'ALREADY_APPLIED' USING ERRCODE = '23505';
    END IF;

    IF v_job.assessment_required THEN
        -- Lock template FOR SHARE until transaction completes so a concurrent
        -- edit cannot demote it to 'draft' after validation and before INSERT.
        -- EvalPlanQual re-checks status IN ('approved', 'locked') if we wait on a writer.
        -- Lock order matches start_job_assessment & prevent_locked_job_delete: jobs -> templates.
        SELECT *
        INTO v_template
        FROM public.job_assessment_templates
        WHERE job_id = p_job_id
          AND status IN ('approved', 'locked')
        FOR SHARE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'ASSESSMENT_NOT_READY' USING ERRCODE = '22000';
        END IF;

        SELECT
            COUNT(*),
            COUNT(*) FILTER (
                WHERE public.is_valid_mcq_options(options)
                  AND correct_option IN ('A', 'B', 'C', 'D')
            )
        INTO v_q_count, v_valid_q
        FROM public.job_assessment_template_questions
        WHERE template_id = v_template.id;

        IF v_q_count <> 30 OR v_valid_q <> 30 THEN
            RAISE EXCEPTION 'ASSESSMENT_NOT_READY' USING ERRCODE = '22000';
        END IF;

        v_init_status := 'assessment_invited';
    ELSE
        v_init_status := 'applied';
    END IF;

    INSERT INTO public.applicants (
        job_id,
        student_user_id,
        status,
        cv_storage_path,
        assessment_id
    )
    VALUES (
        p_job_id,
        p_student_user_id,
        v_init_status,
        p_cv_storage_path,
        NULL
    )
    RETURNING * INTO v_applicant;

    RETURN jsonb_build_object(
        'applicant_id', v_applicant.id,
        'job_id', v_applicant.job_id,
        'status', v_applicant.status,
        'assessment_required', v_job.assessment_required,
        'assessment_id', v_applicant.assessment_id,
        'applied_at', v_applicant.applied_at
    );
END;
$$;

-- ----------------------------------------------------------------------------
-- 10. Transactional RPC: Start the SINGLE 15-minute / 30-MCQ Job Assessment
--     - Checks applicant eligibility FIRST (before existing-attempt return!).
--     - Separates completed & expired attempts cleanly (never restarts).
--     - Reads clock_timestamp() ONLY AFTER acquiring all locks so lock
--       contention cannot reduce the student's 15-minute duration.
--     - Reads approved template questions directly inside the DB transaction.
--     - Locks template atomically on the first attempt.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.start_job_assessment(
    p_job_id          UUID,
    p_student_user_id TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_job           public.jobs%ROWTYPE;
    v_applicant     public.applicants%ROWTYPE;
    v_template      public.job_assessment_templates%ROWTYPE;
    v_existing      public.assessments%ROWTYPE;
    v_assessment_id UUID;
    v_tq            RECORD;
    v_idx           INT := 0;
    v_total_tq      INT := 0;
    v_valid_tq      INT := 0;
    v_shuffled_opts JSONB;
    v_new_correct   TEXT;
    v_now           TIMESTAMPTZ;
    v_expires_at    TIMESTAMPTZ;
    v_letters       TEXT[] := ARRAY['A', 'B', 'C', 'D'];
    v_opt_rec       RECORD;
    v_pos           INT;
BEGIN
    SELECT *
    INTO v_job
    FROM public.jobs
    WHERE id = p_job_id
    FOR SHARE;

    IF NOT FOUND OR NOT v_job.assessment_required THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_REQUIRED' USING ERRCODE = '22000';
    END IF;

    -- Lock applicant row (student must click Apply Now BEFORE starting)
    SELECT *
    INTO v_applicant
    FROM public.applicants
    WHERE job_id = p_job_id
      AND student_user_id = p_student_user_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'APPLICATION_NOT_FOUND' USING ERRCODE = 'P0002';
    END IF;

    -- Check existing attempt state alongside eligibility
    SELECT *
    INTO v_existing
    FROM public.assessments
    WHERE job_id = p_job_id
      AND student_user_id = p_student_user_id
      AND assessment_type = 'job_assigned';

    -- Eligibility FIRST: rejected/shortlisted/hired/interview-invited/under-review
    -- applicants CANNOT resume OR start an assessment via this endpoint.
    IF v_applicant.status IN ('rejected', 'hired', 'shortlisted', 'interview_invited', 'under_review', 'screening') THEN
        RAISE EXCEPTION 'APPLICANT_INELIGIBLE' USING ERRCODE = '42501';
    END IF;

    IF FOUND THEN
        IF v_existing.status IN ('submitted', 'evaluated') THEN
            -- Direct caller to the separate result/history endpoint
            RAISE EXCEPTION 'ASSESSMENT_ALREADY_COMPLETED' USING ERRCODE = '23505';
        END IF;

        v_now := clock_timestamp();
        IF v_existing.status = 'expired'
           OR (v_existing.expires_at IS NOT NULL AND v_now >= v_existing.expires_at) THEN
            RAISE EXCEPTION 'ASSESSMENT_EXPIRED' USING ERRCODE = '22000';
        END IF;

        -- Only resumable if applicant is still eligible and attempt is active
        IF v_applicant.status NOT IN ('assessment_invited', 'applied') THEN
            RAISE EXCEPTION 'APPLICANT_INELIGIBLE' USING ERRCODE = '42501';
        END IF;

        RETURN jsonb_build_object(
            'assessment_id', v_existing.id,
            'already_started', TRUE,
            'status', v_existing.status,
            'started_at', v_existing.started_at,
            'expires_at', v_existing.expires_at,
            'server_now', v_now
        );
    END IF;

    -- Starting a BRAND-NEW attempt requires eligible applicant & open job
    IF v_applicant.status NOT IN ('assessment_invited', 'applied') THEN
        RAISE EXCEPTION 'APPLICANT_INELIGIBLE' USING ERRCODE = '42501';
    END IF;

    IF v_job.status <> 'open' THEN
        RAISE EXCEPTION 'JOB_NOT_AVAILABLE' USING ERRCODE = '22000';
    END IF;

    -- Lock template row atomically BEFORE validating & stamping wall-clock time
    SELECT *
    INTO v_template
    FROM public.job_assessment_templates
    WHERE job_id = p_job_id
      AND status IN ('approved', 'locked')
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_READY' USING ERRCODE = '22000';
    END IF;

    SELECT
        COUNT(*),
        COUNT(*) FILTER (
            WHERE public.is_valid_mcq_options(options)
              AND correct_option IN ('A', 'B', 'C', 'D')
        )
    INTO v_total_tq, v_valid_tq
    FROM public.job_assessment_template_questions
    WHERE template_id = v_template.id;

    IF v_total_tq <> 30 OR v_valid_tq <> 30 THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_READY' USING ERRCODE = '22000';
    END IF;

    -- Acquire wall-clock start time ONLY AFTER all locks & validation succeed
    -- so lock contention can NEVER reduce the student's 15-minute duration.
    v_now := clock_timestamp();
    v_expires_at := v_now + INTERVAL '15 minutes';

    INSERT INTO public.assessments (
        job_id,
        student_user_id,
        template_id,
        title,
        skill_domain,
        difficulty,
        assessment_type,
        selected_skills,
        question_count,
        duration_mins,
        model_used,
        status,
        questions_json,
        auto_submitted,
        started_at,
        expires_at
    )
    VALUES (
        p_job_id,
        p_student_user_id,
        v_template.id,
        LEFT(v_job.title || ' — Skill Assessment', 160),
        LEFT(array_to_string(v_job.required_skills, ', '), 200),
        'Job Assessment',
        'job_assigned',
        COALESCE(v_job.required_skills, '{}'::text[]),
        30,
        15,
        v_template.model_used,
        'in_progress',
        '[]'::jsonb,
        FALSE,
        v_now,
        v_expires_at
    )
    RETURNING id INTO v_assessment_id;

    -- Snapshot exact template questions in shuffled order with shuffled options
    FOR v_tq IN
        SELECT *
        FROM public.job_assessment_template_questions
        WHERE template_id = v_template.id
        ORDER BY random()
    LOOP
        v_shuffled_opts := '[]'::jsonb;
        v_new_correct := NULL;
        v_pos := 1;

        FOR v_opt_rec IN
            SELECT elem->>'key' AS old_key, elem->>'text' AS opt_text
            FROM jsonb_array_elements(v_tq.options) AS elem
            ORDER BY random()
        LOOP
            v_shuffled_opts := v_shuffled_opts || jsonb_build_object(
                'key', v_letters[v_pos],
                'text', v_opt_rec.opt_text
            );
            IF v_opt_rec.old_key = v_tq.correct_option THEN
                v_new_correct := v_letters[v_pos];
            END IF;
            v_pos := v_pos + 1;
        END LOOP;

        IF v_new_correct IS NULL OR jsonb_array_length(v_shuffled_opts) <> 4 THEN
            RAISE EXCEPTION 'INVALID_SNAPSHOT_OPTION_MAPPING' USING ERRCODE = '22000';
        END IF;

        INSERT INTO public.assessment_questions (
            assessment_id,
            order_index,
            skill_name,
            normalized_skill_key,
            difficulty,
            question_text,
            options,
            correct_option,
            explanation
        )
        VALUES (
            v_assessment_id,
            v_idx,
            v_tq.skill_name,
            v_tq.normalized_skill_key,
            v_tq.difficulty,
            v_tq.question_text,
            v_shuffled_opts,
            v_new_correct,
            v_tq.explanation
        );
        v_idx := v_idx + 1;
    END LOOP;

    -- Lock template atomically on first real attempt
    IF v_template.status = 'approved' THEN
        UPDATE public.job_assessment_templates
        SET status = 'locked'
        WHERE id = v_template.id;
    END IF;

    -- Link attempt to existing applicant record
    UPDATE public.applicants
    SET assessment_id = v_assessment_id
    WHERE id = v_applicant.id;

    RETURN jsonb_build_object(
        'assessment_id', v_assessment_id,
        'already_started', FALSE,
        'status', 'in_progress',
        'started_at', v_now,
        'expires_at', v_expires_at,
        'server_now', v_now
    );
END;
$$;

-- ----------------------------------------------------------------------------
-- 11. Transactional RPC: Save in-progress answers (strict clock_timestamp(),
--     FOR UPDATE, shared payload validation)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.save_job_assessment_progress(
    p_assessment_id   UUID,
    p_student_user_id TEXT,
    p_answers         JSONB
)
RETURNS INT
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_assessment public.assessments%ROWTYPE;
    v_ans        JSONB;
    v_qid        UUID;
    v_selected   TEXT;
    v_saved      INT := 0;
    v_now        TIMESTAMPTZ;
BEGIN
    SELECT *
    INTO v_assessment
    FROM public.assessments
    WHERE id = p_assessment_id
      AND student_user_id = p_student_user_id
      AND assessment_type = 'job_assigned'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_FOUND' USING ERRCODE = 'P0002';
    END IF;

    IF v_assessment.status IN ('submitted', 'evaluated') THEN
        RAISE EXCEPTION 'ASSESSMENT_ALREADY_SUBMITTED' USING ERRCODE = '23505';
    END IF;

    -- Strict wall-clock expiry check AFTER lock acquisition
    v_now := clock_timestamp();
    IF v_assessment.expires_at IS NOT NULL AND v_now >= v_assessment.expires_at THEN
        RAISE EXCEPTION 'ASSESSMENT_EXPIRED' USING ERRCODE = '22000';
    END IF;

    IF v_assessment.status <> 'in_progress' THEN
        RAISE EXCEPTION 'INVALID_ASSESSMENT_STATE' USING ERRCODE = '22000';
    END IF;

    PERFORM public.validate_answer_payload(p_assessment_id, p_answers, TRUE);

    FOR v_ans IN SELECT * FROM jsonb_array_elements(p_answers)
    LOOP
        v_qid := public.safe_parse_uuid(v_ans->>'question_id', 'question_id');
        v_selected := UPPER(TRIM(v_ans->>'selected_option'));

        INSERT INTO public.assessment_responses (
            assessment_id,
            question_id,
            student_user_id,
            selected_option,
            is_correct,
            answered_at
        )
        VALUES (
            p_assessment_id,
            v_qid,
            p_student_user_id,
            v_selected,
            NULL,
            v_now
        )
        ON CONFLICT (assessment_id, question_id)
        DO UPDATE SET
            selected_option = EXCLUDED.selected_option,
            is_correct = NULL,
            answered_at = EXCLUDED.answered_at,
            updated_at = v_now;

        v_saved := v_saved + 1;
    END LOOP;

    RETURN v_saved;
END;
$$;

-- ----------------------------------------------------------------------------
-- 12. Transactional RPC: Strict atomic submit / lazy auto-finalize
--     - Uses clock_timestamp() AFTER acquiring FOR UPDATE lock.
--     - ZERO grace period: at or after expires_at, ANY non-empty p_answers
--       payload is rejected with ASSESSMENT_EXPIRED.
--     - Lazy auto-finalization passes p_answers = '[]'::jsonb and grades ONLY
--       previously saved draft responses (unanswered = 0 marks).
--     - Uses shared validate_answer_payload() helper (controlled UUID errors).
--     - Computes all metrics, band, breakdown & auto_submitted server-side.
--     - Never overwrites a later HR recruitment decision on applicants.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.submit_job_assessment(
    p_assessment_id   UUID,
    p_student_user_id TEXT,
    p_answers         JSONB DEFAULT '[]'::jsonb
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_assessment      public.assessments%ROWTYPE;
    v_total           INT := 0;
    v_correct         INT := 0;
    v_incorrect       INT := 0;
    v_score           NUMERIC(5, 2) := 0.00;
    v_band            TEXT := 'FAIL';
    v_is_overdue      BOOLEAN := FALSE;
    v_payload_len     INT := 0;
    v_ans             JSONB;
    v_qid             UUID;
    v_selected        TEXT;
    v_correct_opt     TEXT;
    v_skill_breakdown JSONB := '{}'::jsonb;
    v_strengths       TEXT[] := '{}'::text[];
    v_weaknesses      TEXT[] := '{}'::text[];
    v_recs            JSONB := '[]'::jsonb;
    v_feedback        TEXT;
    v_result_id       UUID;
    v_now             TIMESTAMPTZ;
    v_submitted_at    TIMESTAMPTZ;
BEGIN
    SELECT *
    INTO v_assessment
    FROM public.assessments
    WHERE id = p_assessment_id
      AND student_user_id = p_student_user_id
      AND assessment_type = 'job_assigned'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_FOUND' USING ERRCODE = 'P0002';
    END IF;

    IF v_assessment.status IN ('submitted', 'evaluated') THEN
        RAISE EXCEPTION 'ASSESSMENT_ALREADY_SUBMITTED' USING ERRCODE = '23505';
    END IF;

    IF v_assessment.status <> 'in_progress' THEN
        RAISE EXCEPTION 'INVALID_ASSESSMENT_STATE' USING ERRCODE = '22000';
    END IF;

    SELECT COUNT(*)
    INTO v_total
    FROM public.assessment_questions
    WHERE assessment_id = p_assessment_id;

    IF v_total <> 30 THEN
        RAISE EXCEPTION 'INVALID_QUESTION_COUNT' USING ERRCODE = '22000';
    END IF;

    -- Shared strict validation (structure, safe UUIDs, duplicates, ownership)
    v_payload_len := public.validate_answer_payload(p_assessment_id, p_answers, FALSE);

    -- Strict wall-clock expiry check AFTER lock & validation
    v_now := clock_timestamp();
    v_is_overdue := (v_assessment.expires_at IS NOT NULL AND v_now >= v_assessment.expires_at);

    IF v_is_overdue AND v_payload_len > 0 THEN
        RAISE EXCEPTION 'ASSESSMENT_EXPIRED' USING ERRCODE = '22000';
    END IF;

    v_submitted_at := CASE
        WHEN v_is_overdue THEN v_assessment.expires_at
        ELSE v_now
    END;

    IF NOT v_is_overdue AND v_payload_len > 0 THEN
        FOR v_ans IN SELECT * FROM jsonb_array_elements(p_answers)
        LOOP
            v_qid := public.safe_parse_uuid(v_ans->>'question_id', 'question_id');
            v_selected := UPPER(TRIM(v_ans->>'selected_option'));

            SELECT correct_option
            INTO v_correct_opt
            FROM public.assessment_questions
            WHERE id = v_qid
              AND assessment_id = p_assessment_id;

            INSERT INTO public.assessment_responses (
                assessment_id,
                question_id,
                student_user_id,
                selected_option,
                is_correct,
                answered_at
            )
            VALUES (
                p_assessment_id,
                v_qid,
                p_student_user_id,
                v_selected,
                (v_selected = v_correct_opt),
                v_submitted_at
            )
            ON CONFLICT (assessment_id, question_id)
            DO UPDATE SET
                selected_option = EXCLUDED.selected_option,
                is_correct = EXCLUDED.is_correct,
                answered_at = EXCLUDED.answered_at,
                updated_at = v_now;
        END LOOP;
    END IF;

    -- Grade ALL previously saved draft responses deterministically (unanswered = 0 marks)
    UPDATE public.assessment_responses ar
    SET is_correct = (ar.selected_option = aq.correct_option),
        updated_at = v_now
    FROM public.assessment_questions aq
    WHERE ar.assessment_id = p_assessment_id
      AND ar.student_user_id = p_student_user_id
      AND aq.id = ar.question_id
      AND aq.assessment_id = p_assessment_id;

    SELECT COUNT(*) FILTER (WHERE is_correct = TRUE)
    INTO v_correct
    FROM public.assessment_responses
    WHERE assessment_id = p_assessment_id
      AND student_user_id = p_student_user_id;

    v_incorrect := v_total - v_correct;
    v_score := ROUND((v_correct::numeric / v_total::numeric) * 100.0, 2);

    IF v_score >= 70.00 THEN
        v_band := 'PASS';
    ELSIF v_score >= 50.00 THEN
        v_band := 'BORDERLINE';
    ELSE
        v_band := 'FAIL';
    END IF;

    WITH skill_agg AS (
        SELECT
            aq.normalized_skill_key,
            MIN(aq.skill_name) AS skill_name,
            COUNT(*)::int AS total_q,
            COUNT(*) FILTER (WHERE COALESCE(ar.is_correct, FALSE) = TRUE)::int AS correct_q
        FROM public.assessment_questions aq
        LEFT JOIN public.assessment_responses ar
          ON ar.assessment_id = p_assessment_id
         AND ar.question_id = aq.id
         AND ar.student_user_id = p_student_user_id
        WHERE aq.assessment_id = p_assessment_id
        GROUP BY aq.normalized_skill_key
    ),
    skill_scored AS (
        SELECT
            normalized_skill_key,
            skill_name,
            total_q,
            correct_q,
            (total_q - correct_q) AS incorrect_q,
            ROUND((correct_q::numeric / GREATEST(total_q, 1)::numeric) * 100.0, 2) AS pct,
            CASE
                WHEN ROUND((correct_q::numeric / GREATEST(total_q, 1)::numeric) * 100.0, 2) >= 70.00 THEN 'strength'
                WHEN ROUND((correct_q::numeric / GREATEST(total_q, 1)::numeric) * 100.0, 2) >= 50.00 THEN 'developing'
                ELSE 'weakness'
            END AS lvl
        FROM skill_agg
    )
    SELECT
        COALESCE(
            jsonb_object_agg(
                skill_name,
                jsonb_build_object(
                    'normalized_key', normalized_skill_key,
                    'total', total_q,
                    'correct', correct_q,
                    'incorrect', incorrect_q,
                    'percentage', pct,
                    'level', lvl
                )
            ),
            '{}'::jsonb
        ),
        COALESCE(ARRAY_AGG(skill_name ORDER BY pct DESC, skill_name ASC) FILTER (WHERE lvl = 'strength'), '{}'::text[]),
        COALESCE(ARRAY_AGG(skill_name ORDER BY pct ASC, skill_name ASC) FILTER (WHERE lvl = 'weakness'), '{}'::text[]),
        COALESCE(
            jsonb_agg(
                jsonb_build_object(
                    'skill_name', skill_name,
                    'priority', CASE lvl WHEN 'weakness' THEN 'high' WHEN 'developing' THEN 'medium' ELSE 'low' END,
                    'message', skill_name || ': ' || correct_q || '/' || total_q || ' (' || ROUND(pct, 0) || '%).',
                    'suggested_action',
                    CASE lvl
                        WHEN 'weakness' THEN 'Review core ' || skill_name || ' fundamentals before interviewing.'
                        WHEN 'developing' THEN 'Strengthen applied ' || skill_name || ' topics.'
                        ELSE 'Solid performance demonstrated on ' || skill_name || ' assessment questions.'
                    END
                )
                ORDER BY pct ASC, skill_name ASC
            ),
            '[]'::jsonb
        )
    INTO v_skill_breakdown, v_strengths, v_weaknesses, v_recs
    FROM skill_scored;

    v_feedback := 'Job assessment result: ' || v_correct || '/' || v_total || ' (' || v_score || '%) — ' || v_band || '.'
        || CASE WHEN v_is_overdue THEN ' Automatically finalized at timer expiry using previously saved answers.' ELSE '' END;

    INSERT INTO public.assessment_results (
        assessment_id,
        student_user_id,
        overall_score,
        marks_obtained,
        total_marks,
        total_questions,
        correct_count,
        incorrect_count,
        result_band,
        skill_breakdown,
        strengths,
        weaknesses,
        recommendations,
        ai_feedback,
        evaluator_model,
        evidence_type,
        evaluated_at
    )
    VALUES (
        p_assessment_id,
        p_student_user_id,
        v_score,
        v_correct,
        v_total,
        v_total,
        v_correct,
        v_incorrect,
        v_band,
        v_skill_breakdown,
        v_strengths,
        v_weaknesses,
        v_recs,
        v_feedback,
        'deterministic-job-mcq-scorer-v1',
        'job_assigned',
        v_now
    )
    RETURNING id INTO v_result_id;

    UPDATE public.assessments
    SET status = 'evaluated',
        auto_submitted = v_is_overdue,
        submitted_at = v_submitted_at
    WHERE id = p_assessment_id;

    UPDATE public.applicants
    SET status = 'assessment_completed'
    WHERE job_id = v_assessment.job_id
      AND student_user_id = p_student_user_id
      AND assessment_id = p_assessment_id
      AND status IN ('applied', 'assessment_invited');

    RETURN jsonb_build_object(
        'result_id', v_result_id,
        'assessment_id', p_assessment_id,
        'marks_obtained', v_correct,
        'total_marks', v_total,
        'overall_score', v_score,
        'result_band', v_band,
        'auto_submitted', v_is_overdue,
        'submitted_at', v_submitted_at,
        'evaluated_at', v_now
    );
END;
$$;

-- ----------------------------------------------------------------------------
-- 13. Row Level Security & Least-Privilege Grants
-- ----------------------------------------------------------------------------
ALTER TABLE public.job_assessment_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.job_assessment_template_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assessment_integrity_events ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.job_assessment_templates TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.job_assessment_template_questions TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.assessment_integrity_events TO service_role;

REVOKE EXECUTE ON FUNCTION public.normalize_question_stem(TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.normalize_question_stem(TEXT)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.safe_parse_uuid(TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.safe_parse_uuid(TEXT, TEXT)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.is_valid_mcq_options(JSONB)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.is_valid_mcq_options(JSONB)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.validate_answer_payload(UUID, JSONB, BOOLEAN)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.validate_answer_payload(UUID, JSONB, BOOLEAN)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.replace_job_template_questions(UUID, TEXT, TEXT, JSONB)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.replace_job_template_questions(UUID, TEXT, TEXT, JSONB)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.apply_for_job(UUID, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.apply_for_job(UUID, TEXT, TEXT)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.start_job_assessment(UUID, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.start_job_assessment(UUID, TEXT)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.save_job_assessment_progress(UUID, TEXT, JSONB)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.save_job_assessment_progress(UUID, TEXT, JSONB)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.submit_job_assessment(UUID, TEXT, JSONB)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.submit_job_assessment(UUID, TEXT, JSONB)
    TO service_role;
