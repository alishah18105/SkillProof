-- ============================================================================
-- SkillProof Phase 4: Independent Recruitment Workflow & Assessment Tracking
-- ============================================================================
-- Prerequisite: execute 20261222a_phase4_application_statuses.sql first so
-- all new public.application_status enum values are committed.
--
-- Changes (strictly preserves Phase 1, 2, and 3 data and security guarantees):
--   1. apply_for_job():
--      Always sets initial applicants.status = 'applied' regardless of whether
--      an assessment is required. Assessment pending/completed state is derived
--      independently from public.jobs.assessment_required + public.assessments.
--   2. start_job_assessment():
--      Rejects starting/resuming attempts for any applicant whose recruitment
--      status has moved beyond initial application (all Phase 4 post-applied
--      statuses plus legacy 'screening' and 'interview_invited').
--      Preserves legacy 'assessment_invited' compatibility for older rows.
--   3. submit_job_assessment():
--      NO LONGER modifies public.applicants.status when an assessment finishes.
--      Submitting an assessment marks public.assessments.status = 'evaluated'
--      and stores assessment_results; recruitment status remains strictly
--      HR-controlled.
--
-- Re-applies least-privilege EXECUTE grants (service_role only).
-- Does NOT modify existing applicant rows, assessment records, or templates.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. apply_for_job(): Always initialize recruitment status to 'applied'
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
    v_init_status public.application_status := 'applied';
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
-- 2. start_job_assessment(): Eligibility check covers all Phase 4 statuses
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

    -- Eligibility FIRST: any applicant whose recruitment status has moved past
    -- initial 'applied' (or legacy 'assessment_invited') CANNOT start or resume.
    IF v_applicant.status NOT IN ('applied', 'assessment_invited') THEN
        RAISE EXCEPTION 'APPLICANT_INELIGIBLE' USING ERRCODE = '42501';
    END IF;

    IF FOUND THEN
        IF v_existing.status IN ('submitted', 'evaluated') THEN
            RAISE EXCEPTION 'ASSESSMENT_ALREADY_COMPLETED' USING ERRCODE = '23505';
        END IF;

        v_now := clock_timestamp();
        IF v_existing.status = 'expired'
           OR (v_existing.expires_at IS NOT NULL AND v_now >= v_existing.expires_at) THEN
            RAISE EXCEPTION 'ASSESSMENT_EXPIRED' USING ERRCODE = '22000';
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

    -- Link attempt to existing applicant record without altering recruitment status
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
-- 3. submit_job_assessment(): NEVER modify applicants.status on submission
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

    -- Phase 4: Assessment completion NEVER alters public.applicants.status.
    -- Recruitment status stays strictly HR-controlled (e.g. remains 'applied'
    -- until HR updates it to 'under_review', 'shortlisted', etc.).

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
-- 4. Re-apply least-privilege EXECUTE grants (service_role only)
-- ----------------------------------------------------------------------------
REVOKE EXECUTE ON FUNCTION public.apply_for_job(UUID, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.apply_for_job(UUID, TEXT, TEXT)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.start_job_assessment(UUID, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.start_job_assessment(UUID, TEXT)
    TO service_role;

REVOKE EXECUTE ON FUNCTION public.submit_job_assessment(UUID, TEXT, JSONB)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.submit_job_assessment(UUID, TEXT, JSONB)
    TO service_role;
