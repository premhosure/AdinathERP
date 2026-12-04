-- ============================================================================
-- Adinath Agri Services ERP — Supabase PostgREST / Data API Lockdown Script
-- Run in the Supabase SQL Editor on Staging (Sub-Milestone 0.7) and Production
-- before exposing the project, per docs/SECURITY_PLAN.md Section 4.
-- ============================================================================

-- 1. Revoke all direct schema & table access from Supabase public API roles.
REVOKE ALL ON SCHEMA public FROM anon, authenticated;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM anon, authenticated;

-- 2. Ensure future Alembic-created objects also grant zero access to anon/authenticated.
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated;

-- 3. Enable Row-Level Security with zero policies (deny-all for Data API roles)
--    across all Phase 0 tables as defense-in-depth.
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'alembic_version',
        'roles',
        'permissions',
        'role_permissions',
        'users',
        'user_roles',
        'user_sessions',
        'refresh_tokens',
        'idempotency_keys',
        'businesses',
        'locations',
        'financial_years',
        'document_sequences',
        'audit_logs'
    ]
    LOOP
        IF to_regclass(format('public.%I', tbl)) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        END IF;
    END LOOP;
END
$$;

-- Note: Also disable Data API (PostgREST) in Supabase Project Settings -> API
-- when not needed, and connect FastAPI strictly over TLS (?sslmode=require).
