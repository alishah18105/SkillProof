-- ============================================================================
-- SkillProof — Optional Migration: CV Storage Ownership Constraint & Bucket Policy
-- ============================================================================
-- The existing public.student_profiles table ALREADY includes:
--   cv_storage_path TEXT
--   cv_filename     TEXT
--   cv_uploaded_at  TIMESTAMPTZ
--
-- FastAPI uses those existing columns immediately — no schema breakage!
-- Run this optional migration in Supabase SQL Editor if you want an extra
-- database-level invariant guaranteeing cv_storage_path is strictly scoped
-- to the owning user's directory and contains no path traversal.
-- ============================================================================

DO $$ BEGIN
    ALTER TABLE public.student_profiles
        ADD CONSTRAINT chk_student_cv_storage_path_owner
        CHECK (
            cv_storage_path IS NULL
            OR (
                cv_storage_path LIKE 'users/' || user_id || '/documents/%'
                AND POSITION('..' IN cv_storage_path) = 0
                AND POSITION(E'\\' IN cv_storage_path) = 0
            )
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- Confirm private bucket `skillproof-documents` stays private (public = false):
-- (Supabase Storage API rejects anon/public reads when public = false and no
--  permissive storage.objects RLS policies exist. FastAPI accesses it strictly
--  with the backend-only SUPABASE_SECRET_KEY / legacy service_role key.)
UPDATE storage.buckets
SET public = false
WHERE id = 'skillproof-documents';
