-- ============================================================================
-- SkillProof — Phase 1: AI CV Skill Extraction & Student Skill Confirmation
-- ============================================================================
-- Additive migration — does NOT overwrite existing users, student_profiles,
-- jobs, applicants, or assessments tables.
--
-- Security:
-- - RLS is enabled with deny-by-default for anon/authenticated roles.
-- - FastAPI accesses these tables strictly via service_role after verifying
--   Firebase ID tokens, student role, and record ownership.
-- - CV extraction and student confirmation are NEVER treated as
--   assessment-verified proficiency.
-- ============================================================================

-- 1. CV Extraction History / Latest Analysis Result
CREATE TABLE IF NOT EXISTS public.cv_extractions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_user_id   TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    cv_storage_path   TEXT NOT NULL,
    cv_filename       TEXT,
    status            TEXT NOT NULL CHECK (status IN ('succeeded', 'failed')),
    error_code        TEXT,
    error_message     TEXT,
    model_used        TEXT,
    extracted_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_char_count    INT NOT NULL DEFAULT 0 CHECK (raw_char_count >= 0),
    extracted_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_cv_extractions_student_time
    ON public.cv_extractions (student_user_id, extracted_at DESC);

-- 2. Normalized Student Skills (extracted vs manually_added vs confirmed)
CREATE TABLE IF NOT EXISTS public.student_skills (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_user_id TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL CHECK (char_length(TRIM(name)) >= 1 AND char_length(name) <= 80),
    normalized_key  TEXT NOT NULL CHECK (normalized_key = LOWER(TRIM(normalized_key))),
    category        TEXT NOT NULL,
    source          TEXT NOT NULL CHECK (source IN ('cv_extracted', 'manually_added', 'student_confirmed')),
    evidence        TEXT,
    is_confirmed    BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (student_user_id, normalized_key)
);

CREATE INDEX IF NOT EXISTS idx_student_skills_student
    ON public.student_skills (student_user_id);

CREATE INDEX IF NOT EXISTS idx_student_skills_student_confirmed
    ON public.student_skills (student_user_id, is_confirmed);

DROP TRIGGER IF EXISTS trg_student_skills_updated_at ON public.student_skills;
CREATE TRIGGER trg_student_skills_updated_at
    BEFORE UPDATE ON public.student_skills
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Row Level Security (deny-by-default for client roles)
ALTER TABLE public.cv_extractions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.student_skills ENABLE ROW LEVEL SECURITY;

-- Explicit service_role grants only (FastAPI backend access)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cv_extractions TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.student_skills TO service_role;
