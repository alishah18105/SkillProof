-- ============================================================================
-- SkillProof — Initial Supabase PostgreSQL Schema (Phase 1)
-- Tagline: "Don't just claim your skills. Prove them."
-- ============================================================================
-- Run this script in the Supabase SQL Editor (Project -> SQL Editor -> New Query).
--
-- Security Architecture:
-- - Firebase Authentication is the identity provider (UIDs are TEXT, e.g. 'abc123...').
-- - FastAPI verifies Firebase ID tokens using Firebase Admin SDK and accesses
--   this database using the Supabase service_role key (backend-only, NEVER in frontend).
-- - Row Level Security (RLS) is enabled on all tables with deny-by-default for
--   anon/authenticated Supabase roles so clients cannot bypass FastAPI authorization.
-- ============================================================================

-- Required extension for UUID generation
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ----------------------------------------------------------------------------
-- Enums
-- ----------------------------------------------------------------------------
DO $$ BEGIN
    CREATE TYPE user_role AS ENUM ('student', 'hr');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE job_status AS ENUM ('draft', 'open', 'closed', 'archived');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE application_status AS ENUM (
        'applied',
        'screening',
        'assessment_invited',
        'assessment_completed',
        'shortlisted',
        'rejected',
        'hired'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE assessment_status AS ENUM (
        'draft',
        'assigned',
        'in_progress',
        'submitted',
        'evaluated',
        'expired'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- ----------------------------------------------------------------------------
-- Updated-at trigger helper
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------------
-- 1. Core Users (canonical identity + trusted role mapping)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.users (
    id              TEXT PRIMARY KEY,                  -- Firebase Auth UID
    email           TEXT NOT NULL UNIQUE CHECK (email = LOWER(email)),
    role            user_role NOT NULL,
    full_name       TEXT NOT NULL DEFAULT '',
    avatar_url      TEXT,
    auth_provider   TEXT NOT NULL DEFAULT 'password',  -- 'password' | 'google.com'
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON public.users (LOWER(email));
CREATE INDEX IF NOT EXISTS idx_users_email ON public.users (email);
CREATE INDEX IF NOT EXISTS idx_users_role ON public.users (role);

DROP TRIGGER IF EXISTS trg_users_updated_at ON public.users;
CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON public.users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 2. Trusted HR Invitations (controls trusted HR role assignment)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.hr_invitations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT CHECK (email IS NULL OR email = LOWER(email)), -- Optional: lock invite to email
    invite_code_hash TEXT NOT NULL CHECK (char_length(invite_code_hash) = 64), -- SHA-256 hex hash
    company_name    TEXT,
    created_by      TEXT REFERENCES public.users(id) ON DELETE SET NULL,
    expires_at      TIMESTAMPTZ,
    used_by         TEXT REFERENCES public.users(id) ON DELETE SET NULL,
    used_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_hr_invitations_email ON public.hr_invitations (email);

-- ----------------------------------------------------------------------------
-- 3. Student Profiles (extended by Student Module team)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.student_profiles (
    user_id         TEXT PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
    headline        TEXT,
    bio             TEXT,
    university      TEXT,
    degree          TEXT,
    graduation_year INT,
    skills          TEXT[] NOT NULL DEFAULT '{}',
    cv_storage_path TEXT,                              -- e.g. users/{uid}/documents/{uuid}-cv.pdf
    cv_filename     TEXT,
    cv_uploaded_at  TIMESTAMPTZ,
    github_url      TEXT,
    linkedin_url    TEXT,
    portfolio_url   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_student_profiles_updated_at ON public.student_profiles;
CREATE TRIGGER trg_student_profiles_updated_at
    BEFORE UPDATE ON public.student_profiles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 4. HR Profiles (extended by HR Module team)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.hr_profiles (
    user_id         TEXT PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE,
    company_name    TEXT NOT NULL DEFAULT '',
    company_website TEXT,
    job_title       TEXT,
    department      TEXT,
    verified_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_hr_profiles_updated_at ON public.hr_profiles;
CREATE TRIGGER trg_hr_profiles_updated_at
    BEFORE UPDATE ON public.hr_profiles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 5. Jobs (future HR Module)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.jobs (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    hr_user_id               TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title                    TEXT NOT NULL,
    description              TEXT NOT NULL DEFAULT '',
    required_skills          TEXT[] NOT NULL DEFAULT '{}',
    optional_skills          TEXT[] NOT NULL DEFAULT '{}',
    location                 TEXT,
    employment_type          TEXT CHECK (employment_type IS NULL OR employment_type IN ('Full-time', 'Part-time', 'Internship')),
    work_arrangement         TEXT CHECK (work_arrangement IS NULL OR work_arrangement IN ('Remote', 'On-site', 'Hybrid')),
    working_hours            TEXT,
    salary_disclosed         BOOLEAN NOT NULL DEFAULT FALSE,
    salary_details           TEXT,
    assessment_required      BOOLEAN NOT NULL DEFAULT FALSE,
    assessment_duration_mins INT,
    status                   job_status NOT NULL DEFAULT 'draft',
    published_at             TIMESTAMPTZ,
    closed_at                TIMESTAMPTZ,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_jobs_assessment_duration CHECK (
        (assessment_required = FALSE AND assessment_duration_mins IS NULL)
        OR (assessment_required = TRUE AND assessment_duration_mins BETWEEN 15 AND 300)
    )
);

CREATE INDEX IF NOT EXISTS idx_jobs_hr_user_id ON public.jobs (hr_user_id);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON public.jobs (status);
CREATE INDEX IF NOT EXISTS idx_jobs_status_published_at ON public.jobs (status, published_at DESC NULLS LAST);

DROP TRIGGER IF EXISTS trg_jobs_updated_at ON public.jobs;
CREATE TRIGGER trg_jobs_updated_at
    BEFORE UPDATE ON public.jobs
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 6. Applicants (future HR & Student Modules)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.applicants (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID NOT NULL REFERENCES public.jobs(id) ON DELETE CASCADE,
    student_user_id TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    status          application_status NOT NULL DEFAULT 'applied',
    cv_storage_path TEXT,
    notes           TEXT,
    applied_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (job_id, student_user_id)
);

CREATE INDEX IF NOT EXISTS idx_applicants_job_id ON public.applicants (job_id);
CREATE INDEX IF NOT EXISTS idx_applicants_student_user_id ON public.applicants (student_user_id);

DROP TRIGGER IF EXISTS trg_applicants_updated_at ON public.applicants;
CREATE TRIGGER trg_applicants_updated_at
    BEFORE UPDATE ON public.applicants
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 7. Assessments (future AI & Assessment Engine)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.assessments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID REFERENCES public.jobs(id) ON DELETE SET NULL,
    student_user_id TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    skill_domain    TEXT,
    difficulty      TEXT,
    status          assessment_status NOT NULL DEFAULT 'draft',
    questions_json  JSONB NOT NULL DEFAULT '[]'::jsonb,
    duration_mins   INT,
    started_at      TIMESTAMPTZ,
    submitted_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_assessments_student_user_id ON public.assessments (student_user_id);
CREATE INDEX IF NOT EXISTS idx_assessments_job_id ON public.assessments (job_id);

DROP TRIGGER IF EXISTS trg_assessments_updated_at ON public.assessments;
CREATE TRIGGER trg_assessments_updated_at
    BEFORE UPDATE ON public.assessments
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 8. Assessment Results (future AI & Assessment Engine)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.assessment_results (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assessment_id   UUID NOT NULL UNIQUE REFERENCES public.assessments(id) ON DELETE CASCADE,
    student_user_id TEXT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    overall_score   NUMERIC(5, 2),
    skill_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_feedback     TEXT,
    evaluator_model TEXT,
    evaluated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_assessment_results_student ON public.assessment_results (student_user_id);

-- ----------------------------------------------------------------------------
-- Row Level Security (Deny-by-default for client roles; FastAPI uses service_role)
-- ----------------------------------------------------------------------------
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hr_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.student_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hr_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.applicants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assessment_results ENABLE ROW LEVEL SECURITY;

-- Note: service_role bypasses RLS automatically in Supabase, but still needs
-- explicit table/sequence GRANTs in projects without default Data API grants.
-- No public/anon policies or grants are created intentionally so all access
-- goes through FastAPI after Firebase ID token verification and RBAC checks.
GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO service_role;
