-- ============================================================================
-- SkillProof — Phase 3a: Extend application_status Enum
-- ============================================================================
-- Run this script FIRST in the Supabase SQL Editor (before 20261221_hr_job_assessments.sql).
--
-- Why separate?
-- PostgreSQL does not permit using newly added enum values inside the same
-- transaction as ALTER TYPE ... ADD VALUE. Splitting this ensures safe,
-- idempotent execution without transaction errors.
--
-- Existing enum values preserved:
--   'applied', 'screening', 'assessment_invited', 'assessment_completed',
--   'shortlisted', 'rejected', 'hired'
-- ============================================================================

ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'under_review';
ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'interview_invited';
