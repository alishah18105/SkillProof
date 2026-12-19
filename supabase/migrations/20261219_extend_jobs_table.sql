-- ============================================================================
-- SkillProof — Extend Existing public.jobs Table for HR Job Management Module
-- ============================================================================
-- Reuses the existing public.jobs table and job_status enum
-- ('draft', 'open', 'closed', 'archived').
-- API maps 'published' <-> DB enum 'open' cleanly so no destructive enum
-- rewrite is needed.
--
-- Run this migration once in the Supabase SQL Editor before using the new
-- HR Job Management endpoints in production/staging.
-- ============================================================================

ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS optional_skills          TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS work_arrangement         TEXT,
    ADD COLUMN IF NOT EXISTS working_hours            TEXT,
    ADD COLUMN IF NOT EXISTS salary_disclosed         BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS salary_details           TEXT,
    ADD COLUMN IF NOT EXISTS assessment_required      BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS assessment_duration_mins INT,
    ADD COLUMN IF NOT EXISTS published_at             TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS closed_at                TIMESTAMPTZ;

-- Add safe validation constraints (idempotent)
DO $$ BEGIN
    ALTER TABLE public.jobs
        ADD CONSTRAINT chk_jobs_employment_type
        CHECK (
            employment_type IS NULL
            OR employment_type IN ('Full-time', 'Part-time', 'Internship')
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.jobs
        ADD CONSTRAINT chk_jobs_work_arrangement
        CHECK (
            work_arrangement IS NULL
            OR work_arrangement IN ('Remote', 'On-site', 'Hybrid')
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    ALTER TABLE public.jobs
        ADD CONSTRAINT chk_jobs_assessment_duration
        CHECK (
            (assessment_required = FALSE AND assessment_duration_mins IS NULL)
            OR (assessment_required = TRUE AND assessment_duration_mins BETWEEN 15 AND 300)
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- Helpful composite index for Student Portal published job queries
CREATE INDEX IF NOT EXISTS idx_jobs_status_published_at
    ON public.jobs (status, published_at DESC NULLS LAST);

-- Keep service_role privileges explicit (anon/authenticated stay deny-by-default)
GRANT SELECT, INSERT, UPDATE, DELETE ON public.jobs TO service_role;
