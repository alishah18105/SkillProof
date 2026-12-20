-- ============================================================================
-- SkillProof Phase 4a: Add Missing Recruitment Status Enum Values
-- ============================================================================
-- Split into its own migration file because PostgreSQL prohibits referencing
-- newly added enum values inside the same transaction where ALTER TYPE ... ADD
-- VALUE executes.
--
-- Execute this file FIRST, then execute:
--   20261222_phase4_recruitment_workflow.sql
--
-- Preserves all existing enum values (zero data loss, strictly additive):
--   applied, screening, assessment_invited, assessment_completed, shortlisted,
--   rejected, hired, under_review, interview_invited
--
-- Adds missing Phase 4 recruitment statuses so public.applicants.status
-- supports all 11 canonical workflow statuses:
--   1. applied              (existing)
--   2. under_review         (existing)
--   3. review_completed     (added here)
--   4. shortlisted          (existing)
--   5. interview_scheduled  (added here)
--   6. interview_completed  (added here)
--   7. offer_extended       (added here)
--   8. hired                (existing)
--   9. rejected             (existing)
--  10. withdrawn            (added here)
--  11. application_closed   (added here)
-- ============================================================================

ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'review_completed';
ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'interview_scheduled';
ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'interview_completed';
ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'offer_extended';
ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'withdrawn';
ALTER TYPE public.application_status ADD VALUE IF NOT EXISTS 'application_closed';
