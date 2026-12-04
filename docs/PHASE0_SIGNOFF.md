# Phase 0 Review & Sign-Off Summary — Adinath Agri Services ERP

This document tracks completion of **Phase 0 (Sub-Milestones 0.1–0.8)** from `docs/DEVELOPMENT_ROADMAP.md` prior to starting **Phase 1 (Catalog, Units & Batch Inventory)**.

---

## Sub-Milestone Checklist

| Sub-Milestone | Status | Key Verification Evidence |
| :--- | :--- | :--- |
| **0.1 Repository & Tooling Baseline** | `COMPLETE` | `backend/` + `frontend/` skeletons, `.env.example` templates, Ruff, ESLint, Prettier, Vite build. |
| **0.2 Database & Alembic Foundation** | `COMPLETE` | Docker Compose PostgreSQL 16, SQLAlchemy 2.x pool/session/rollback helper, TLS checks, `/health` DB probe, Alembic setup. |
| **0.3 Auth Strategy Gate (`ADR-008`)** | `COMPLETE` | Evaluated Managed vs. Backend-Managed Auth; formally accepted **Option B (Backend-Managed Auth)** in `docs/DECISIONS.md` and `docs/SECURITY_PLAN.md`. |
| **0.4 Auth, RBAC & Idempotency** | `COMPLETE` | Argon2id, short-lived JWT + rotating `HttpOnly` refresh cookies with reuse detection, `revoke-all`, lockout, 5 roles (`OWNER`..`CA`), transactional `idempotency_keys` (`0002_auth_rbac_idempotency`). |
| **0.5 Business Settings, Locations & FYs** | `COMPLETE` | `businesses`, `locations`, `financial_years`, concurrency-safe `document_sequences` (`0003_settings_locations_fy`), 10-thread concurrency test, React Login + Settings/Locations UI + Vitest smoke tests. |
| **0.6 Immutable Audit Infrastructure** | `COMPLETE` | `audit_logs` (`0004_audit_logs`) with `BEFORE UPDATE/DELETE/TRUNCATE` triggers, `erp_app_role` (`SELECT, INSERT` only), secret redactor, and `OWNER`-only `/api/v1/audit/logs`. |
| **0.7 Backup & Recovery Tooling** | `CODE COMPLETE / STAGING DRILL PENDING` | AES-256-GCM + SHA-256 `pg_dump`/`pg_restore` CLI (`app/ops/backup_cli.py`), S3/local storage, Supabase lockdown SQL, and local PostgreSQL restore drill test passing. **Cloud Staging drill awaits Staging Supabase + S3 provisioning.** |
| **0.8 CI, Container & Phase 0 Gate** | `CI READY / STAGING SMOKE PENDING` | `.github/workflows/ci.yml`, portable `backend/Dockerfile`, and full local test suite green. **Staging smoke check + final sign-off pending Drill 2.** |

---

## Remaining Human-Gated Items Before Phase 1

1. **Cloud Staging Drill (`0.7` / `0.8`):** Provision the dedicated **Staging Supabase project** and off-site **S3-compatible bucket**, run `backend/scripts/supabase_lockdown.sql`, execute `backup` + `restore-drill`, and update `docs/RECOVERY_DRILL_LOG.md` with observed RPO/RTO timings.
2. **Phase 1 Business Confirmations (`docs/ERP_REQUIREMENTS.md`):**
   - **`Q4` (Expired Stock Clearance):** Confirm whether expired batches exit inventory *only* via `EXPIRED` write-off / supplier-return vouchers (never via sales billing).
   - **`Q10` (Minimum Selling Price / Cost Floor):** Confirm whether selling below batch purchase cost triggers a non-blocking warning (with permission control) or a hard block.
