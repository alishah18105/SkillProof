-- ============================================================================
-- SkillProof — Grant service_role Privileges for FastAPI Backend Access
-- ============================================================================
-- Problem diagnosed:
--   Supabase REST API returns HTTP 403 (code 42501):
--   "permission denied for table users"
--   Hint: GRANT SELECT ON public.users TO service_role;
--
-- Cause:
--   The tables exist in `public`, and the modern `sb_secret_...` key authenticates
--   as `service_role`, but PostgreSQL privileges were not explicitly granted to
--   `service_role`.
--
-- Security note:
--   This grants access ONLY to `service_role` (used exclusively by FastAPI).
--   `anon` and `authenticated` remain deny-by-default with RLS enabled.
-- ============================================================================

GRANT USAGE ON SCHEMA public TO service_role;

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;

-- Ensure future tables/sequences created in `public` remain accessible to FastAPI
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO service_role;
