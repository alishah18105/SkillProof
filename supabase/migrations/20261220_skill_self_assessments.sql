-- ============================================================================
-- SkillProof — Phase 2: AI-Powered Skill Self-Assessment
-- ============================================================================
-- Safe, additive migration preserving all existing Phase 1 tables and any
-- future/existing HR job-assigned assessments.
--
-- Security Architecture:
-- - RLS enabled (deny-by-default) for anon/authenticated roles.
-- - Backend accesses tables & RPCs strictly via service_role after Firebase
--   ID token verification, student role checks, and ownership enforcement.
-- - Self-assessments are strictly labeled 'self_assessment' and NEVER modify
--   student_skills.source or mark skills as professionally verified.
-- - Correct answers (assessment_questions.correct_option) are never returned
--   before assessment submission.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Safely extend public.assessments (backfill BEFORE NOT NULL / DEFAULT)
-- ----------------------------------------------------------------------------
ALTER TABLE public.assessments
    ADD COLUMN IF NOT EXISTS assessment_type TEXT,
    ADD COLUMN IF NOT EXISTS selected_skills TEXT[],
    ADD COLUMN IF NOT EXISTS question_count INT,
    ADD COLUMN IF NOT EXISTS model_used TEXT,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;

-- Backfill existing records explicitly using job_id relationship
UPDATE public.assessments
SET assessment_type = 'job_assigned'
WHERE assessment_type IS NULL
  AND job_id IS NOT NULL;

UPDATE public.assessments
SET assessment_type = 'self_assessment'
WHERE assessment_type IS NULL
  AND job_id IS NULL;

UPDATE public.assessments
SET selected_skills = '{}'::text[]
WHERE selected_skills IS NULL;

-- Apply defaults, NOT NULL, and CHECK constraints only AFTER safe backfill
ALTER TABLE public.assessments
    ALTER COLUMN assessment_type SET NOT NULL,
    ALTER COLUMN assessment_type SET DEFAULT 'self_assessment',
    ALTER COLUMN selected_skills SET NOT NULL,
    ALTER COLUMN selected_skills SET DEFAULT '{}'::text[];

DO $$ BEGIN
    ALTER TABLE public.assessments
        ADD CONSTRAINT chk_assessments_type
        CHECK (assessment_type IN ('self_assessment', 'job_assigned'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.assessments
        ADD CONSTRAINT chk_assessments_self_no_job
        CHECK (NOT (assessment_type = 'self_assessment' AND job_id IS NOT NULL));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.assessments
        ADD CONSTRAINT chk_assessments_question_count
        CHECK (question_count IS NULL OR (question_count BETWEEN 1 AND 30));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS idx_assessments_student_type_created
    ON public.assessments (student_user_id, assessment_type, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_assessments_status_expires
    ON public.assessments (status, expires_at)
    WHERE status = 'in_progress';

-- ----------------------------------------------------------------------------
-- 2. Normalized Assessment Questions (answer keys stored backend-only)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.assessment_questions (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assessment_id        UUID NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    order_index          INT NOT NULL CHECK (order_index >= 0),
    skill_name           TEXT NOT NULL CHECK (char_length(TRIM(skill_name)) >= 1),
    normalized_skill_key TEXT NOT NULL CHECK (normalized_skill_key = LOWER(TRIM(normalized_skill_key))),
    difficulty           TEXT NOT NULL CHECK (difficulty IN ('Beginner', 'Intermediate', 'Advanced')),
    question_text        TEXT NOT NULL CHECK (char_length(TRIM(question_text)) >= 10),
    options              JSONB NOT NULL CHECK (
                             jsonb_typeof(options) = 'array'
                             AND jsonb_array_length(options) = 4
                         ),
    correct_option       TEXT NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
    explanation          TEXT NOT NULL DEFAULT '',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (assessment_id, order_index)
);

CREATE INDEX IF NOT EXISTS idx_assessment_questions_assessment
    ON public.assessment_questions (assessment_id, order_index);

-- ----------------------------------------------------------------------------
-- 3. Assessment Responses (saved drafts while in_progress; graded on submit)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.assessment_responses (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assessment_id   UUID NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    question_id     UUID NOT NULL REFERENCES public.assessment_questions(id) ON DELETE CASCADE,
    student_user_id TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    selected_option TEXT NOT NULL CHECK (selected_option IN ('A', 'B', 'C', 'D')),
    -- NULL while in_progress so correctness is never exposed before submission
    is_correct      BOOLEAN,
    answered_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (assessment_id, question_id)
);

CREATE INDEX IF NOT EXISTS idx_assessment_responses_assessment
    ON public.assessment_responses (assessment_id);

CREATE INDEX IF NOT EXISTS idx_assessment_responses_student
    ON public.assessment_responses (student_user_id);

DROP TRIGGER IF EXISTS trg_assessment_responses_updated_at ON public.assessment_responses;
CREATE TRIGGER trg_assessment_responses_updated_at
    BEFORE UPDATE ON public.assessment_responses
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 4. Safely extend public.assessment_results (backfill evidence_type first)
-- ----------------------------------------------------------------------------
ALTER TABLE public.assessment_results
    ADD COLUMN IF NOT EXISTS total_questions INT NOT NULL DEFAULT 0 CHECK (total_questions >= 0),
    ADD COLUMN IF NOT EXISTS correct_count   INT NOT NULL DEFAULT 0 CHECK (correct_count >= 0),
    ADD COLUMN IF NOT EXISTS incorrect_count INT NOT NULL DEFAULT 0 CHECK (incorrect_count >= 0),
    ADD COLUMN IF NOT EXISTS strengths       TEXT[] NOT NULL DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS weaknesses      TEXT[] NOT NULL DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS recommendations JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS evidence_type   TEXT;

UPDATE public.assessment_results ar
SET evidence_type = COALESCE(a.assessment_type, CASE WHEN a.job_id IS NOT NULL THEN 'job_assigned' ELSE 'self_assessment' END)
FROM public.assessments a
WHERE ar.assessment_id = a.id
  AND ar.evidence_type IS NULL;

-- Safety fallback if any orphaned row lacked a join match (should not occur due to FK)
UPDATE public.assessment_results
SET evidence_type = 'self_assessment'
WHERE evidence_type IS NULL;

ALTER TABLE public.assessment_results
    ALTER COLUMN evidence_type SET NOT NULL,
    ALTER COLUMN evidence_type SET DEFAULT 'self_assessment';

DO $$ BEGIN
    ALTER TABLE public.assessment_results
        ADD CONSTRAINT chk_assessment_results_evidence_type
        CHECK (evidence_type IN ('self_assessment', 'job_assigned'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS idx_assessment_results_student_evidence
    ON public.assessment_results (student_user_id, evidence_type, evaluated_at DESC);

-- ----------------------------------------------------------------------------
-- 5. Transactional RPC: Create self-assessment + all validated questions
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.create_self_assessment_with_questions(
    p_student_user_id TEXT,
    p_title           TEXT,
    p_skill_domain    TEXT,
    p_selected_skills TEXT[],
    p_question_count  INT,
    p_difficulty      TEXT,
    p_model_used      TEXT,
    p_expires_at      TIMESTAMPTZ,
    p_questions       JSONB
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_assessment_id UUID;
    v_q             JSONB;
    v_idx           INT := 0;
BEGIN
    IF p_questions IS NULL OR jsonb_typeof(p_questions) <> 'array' OR jsonb_array_length(p_questions) <> p_question_count THEN
        RAISE EXCEPTION 'INVALID_QUESTION_COUNT' USING ERRCODE = '22023';
    END IF;

    IF p_question_count IS NULL OR p_question_count < 1 OR p_question_count > 30 THEN
        RAISE EXCEPTION 'INVALID_QUESTION_COUNT' USING ERRCODE = '22023';
    END IF;

    IF p_difficulty NOT IN ('Mixed', 'Beginner', 'Intermediate', 'Advanced') THEN
        RAISE EXCEPTION 'INVALID_DIFFICULTY' USING ERRCODE = '22023';
    END IF;

    IF p_selected_skills IS NULL OR COALESCE(array_length(p_selected_skills, 1), 0) < 1 THEN
        RAISE EXCEPTION 'INVALID_SKILLS' USING ERRCODE = '22023';
    END IF;

    INSERT INTO public.assessments (
        job_id,
        student_user_id,
        title,
        skill_domain,
        difficulty,
        assessment_type,
        selected_skills,
        question_count,
        model_used,
        status,
        questions_json,
        started_at,
        expires_at
    )
    VALUES (
        NULL,
        p_student_user_id,
        p_title,
        p_skill_domain,
        p_difficulty,
        'self_assessment',
        p_selected_skills,
        p_question_count,
        p_model_used,
        'in_progress',
        '[]'::jsonb,
        NOW(),
        p_expires_at
    )
    RETURNING id INTO v_assessment_id;

    FOR v_q IN SELECT * FROM jsonb_array_elements(p_questions)
    LOOP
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
            v_q->>'skill_name',
            LOWER(TRIM(v_q->>'normalized_skill_key')),
            v_q->>'difficulty',
            v_q->>'question_text',
            v_q->'options',
            v_q->>'correct_option',
            COALESCE(v_q->>'explanation', '')
        );
        v_idx := v_idx + 1;
    END LOOP;

    RETURN v_assessment_id;
END;
$$;

-- ----------------------------------------------------------------------------
-- 6. Transactional RPC: Save in-progress draft answers safely (FOR UPDATE)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.save_self_assessment_progress(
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
    v_exists     BOOLEAN;
    v_saved      INT := 0;
    v_now        TIMESTAMPTZ := NOW();
BEGIN
    -- Lock row atomically so autosave can NEVER overwrite a submitted/evaluated assessment
    SELECT *
    INTO v_assessment
    FROM public.assessments
    WHERE id = p_assessment_id
      AND student_user_id = p_student_user_id
      AND assessment_type = 'self_assessment'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_FOUND' USING ERRCODE = 'P0002';
    END IF;

    IF v_assessment.status IN ('submitted', 'evaluated') THEN
        RAISE EXCEPTION 'ASSESSMENT_ALREADY_SUBMITTED' USING ERRCODE = '23505';
    END IF;

    IF v_assessment.status = 'expired' OR (v_assessment.expires_at IS NOT NULL AND v_assessment.expires_at <= v_now) THEN
        RAISE EXCEPTION 'ASSESSMENT_EXPIRED' USING ERRCODE = '22000';
    END IF;

    IF v_assessment.status <> 'in_progress' THEN
        RAISE EXCEPTION 'INVALID_ASSESSMENT_STATE' USING ERRCODE = '22000';
    END IF;

    IF p_answers IS NULL OR jsonb_typeof(p_answers) <> 'array' OR jsonb_array_length(p_answers) < 1 THEN
        RAISE EXCEPTION 'INVALID_ANSWERS_PAYLOAD' USING ERRCODE = '22023';
    END IF;

    FOR v_ans IN SELECT * FROM jsonb_array_elements(p_answers)
    LOOP
        v_qid := (v_ans->>'question_id')::uuid;
        v_selected := UPPER(TRIM(v_ans->>'selected_option'));

        IF v_selected NOT IN ('A', 'B', 'C', 'D') THEN
            RAISE EXCEPTION 'INVALID_SELECTED_OPTION' USING ERRCODE = '22023';
        END IF;

        SELECT TRUE
        INTO v_exists
        FROM public.assessment_questions
        WHERE id = v_qid
          AND assessment_id = p_assessment_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'INVALID_QUESTION_ID' USING ERRCODE = '22023';
        END IF;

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
-- 7. Transactional RPC: Atomic submit + grade + responses + result creation
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.submit_self_assessment(
    p_assessment_id   UUID,
    p_student_user_id TEXT,
    p_answers         JSONB,
    p_strengths       TEXT[],
    p_weaknesses      TEXT[],
    p_recommendations JSONB,
    p_skill_breakdown JSONB,
    p_ai_feedback     TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_assessment     public.assessments%ROWTYPE;
    v_total          INT := 0;
    v_correct        INT := 0;
    v_incorrect      INT := 0;
    v_score          NUMERIC(5, 2) := 0;
    v_ans            JSONB;
    v_qid            UUID;
    v_selected       TEXT;
    v_correct_opt    TEXT;
    v_is_correct     BOOLEAN;
    v_result_id      UUID;
    v_answered_count INT := 0;
    v_now            TIMESTAMPTZ := NOW();
BEGIN
    -- Lock row atomically to prevent concurrent duplicate submissions
    SELECT *
    INTO v_assessment
    FROM public.assessments
    WHERE id = p_assessment_id
      AND student_user_id = p_student_user_id
      AND assessment_type = 'self_assessment'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'ASSESSMENT_NOT_FOUND' USING ERRCODE = 'P0002';
    END IF;

    IF v_assessment.status IN ('submitted', 'evaluated') THEN
        RAISE EXCEPTION 'ASSESSMENT_ALREADY_SUBMITTED' USING ERRCODE = '23505';
    END IF;

    IF v_assessment.status = 'expired' OR (v_assessment.expires_at IS NOT NULL AND v_assessment.expires_at <= v_now) THEN
        -- Note: RAISE EXCEPTION rolls back writes inside this RPC; caller persists expiry status.
        RAISE EXCEPTION 'ASSESSMENT_EXPIRED' USING ERRCODE = '22000';
    END IF;

    IF v_assessment.status <> 'in_progress' THEN
        RAISE EXCEPTION 'INVALID_ASSESSMENT_STATE' USING ERRCODE = '22000';
    END IF;

    SELECT COUNT(*)
    INTO v_total
    FROM public.assessment_questions
    WHERE assessment_id = p_assessment_id;

    IF v_total <= 0 THEN
        RAISE EXCEPTION 'NO_QUESTIONS_FOUND' USING ERRCODE = '22000';
    END IF;

    IF p_answers IS NULL OR jsonb_typeof(p_answers) <> 'array' THEN
        RAISE EXCEPTION 'INVALID_ANSWERS_PAYLOAD' USING ERRCODE = '22023';
    END IF;

    IF jsonb_array_length(p_answers) <> v_total THEN
        RAISE EXCEPTION 'INCOMPLETE_ANSWERS' USING ERRCODE = '22023';
    END IF;

    -- Reject duplicate question_ids in payload directly inside transaction
    IF (
        SELECT COUNT(DISTINCT (elem->>'question_id')::uuid)
        FROM jsonb_array_elements(p_answers) AS elem
    ) <> v_total THEN
        RAISE EXCEPTION 'DUPLICATE_ANSWER' USING ERRCODE = '22023';
    END IF;

    -- Persist & grade every submitted answer deterministically inside transaction
    FOR v_ans IN SELECT * FROM jsonb_array_elements(p_answers)
    LOOP
        v_qid := (v_ans->>'question_id')::uuid;
        v_selected := UPPER(TRIM(v_ans->>'selected_option'));

        IF v_selected NOT IN ('A', 'B', 'C', 'D') THEN
            RAISE EXCEPTION 'INVALID_SELECTED_OPTION' USING ERRCODE = '22023';
        END IF;

        SELECT correct_option
        INTO v_correct_opt
        FROM public.assessment_questions
        WHERE id = v_qid
          AND assessment_id = p_assessment_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'INVALID_QUESTION_ID' USING ERRCODE = '22023';
        END IF;

        v_is_correct := (v_selected = v_correct_opt);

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
            v_is_correct,
            v_now
        )
        ON CONFLICT (assessment_id, question_id)
        DO UPDATE SET
            selected_option = EXCLUDED.selected_option,
            is_correct = EXCLUDED.is_correct,
            answered_at = EXCLUDED.answered_at,
            updated_at = v_now;
    END LOOP;

    SELECT COUNT(*), COUNT(*) FILTER (WHERE is_correct = TRUE)
    INTO v_answered_count, v_correct
    FROM public.assessment_responses
    WHERE assessment_id = p_assessment_id
      AND student_user_id = p_student_user_id;

    IF v_answered_count <> v_total THEN
        RAISE EXCEPTION 'INCOMPLETE_ANSWERS' USING ERRCODE = '22023';
    END IF;

    v_incorrect := v_total - v_correct;
    v_score := ROUND((v_correct::numeric / v_total::numeric) * 100.0, 2);

    INSERT INTO public.assessment_results (
        assessment_id,
        student_user_id,
        overall_score,
        total_questions,
        correct_count,
        incorrect_count,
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
        v_total,
        v_correct,
        v_incorrect,
        COALESCE(p_skill_breakdown, '{}'::jsonb),
        COALESCE(p_strengths, '{}'::text[]),
        COALESCE(p_weaknesses, '{}'::text[]),
        COALESCE(p_recommendations, '[]'::jsonb),
        p_ai_feedback,
        'deterministic-mcq-scorer-v1',
        'self_assessment',
        v_now
    )
    RETURNING id INTO v_result_id;

    UPDATE public.assessments
    SET status = 'evaluated',
        submitted_at = v_now
    WHERE id = p_assessment_id;

    RETURN jsonb_build_object(
        'result_id', v_result_id,
        'assessment_id', p_assessment_id,
        'overall_score', v_score,
        'total_questions', v_total,
        'correct_count', v_correct,
        'incorrect_count', v_incorrect,
        'evaluated_at', v_now
    );
END;
$$;

-- ----------------------------------------------------------------------------
-- 8. Row Level Security & Least-Privilege Grants
-- ----------------------------------------------------------------------------
ALTER TABLE public.assessment_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assessment_responses ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.assessment_questions TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.assessment_responses TO service_role;

REVOKE EXECUTE ON FUNCTION public.create_self_assessment_with_questions(
    TEXT, TEXT, TEXT, TEXT[], INT, TEXT, TEXT, TIMESTAMPTZ, JSONB
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_self_assessment_with_questions(
    TEXT, TEXT, TEXT, TEXT[], INT, TEXT, TEXT, TIMESTAMPTZ, JSONB
) TO service_role;

REVOKE EXECUTE ON FUNCTION public.save_self_assessment_progress(
    UUID, TEXT, JSONB
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.save_self_assessment_progress(
    UUID, TEXT, JSONB
) TO service_role;

REVOKE EXECUTE ON FUNCTION public.submit_self_assessment(
    UUID, TEXT, JSONB, TEXT[], TEXT[], JSONB, JSONB, TEXT
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.submit_self_assessment(
    UUID, TEXT, JSONB, TEXT[], TEXT[], JSONB, JSONB, TEXT
) TO service_role;
