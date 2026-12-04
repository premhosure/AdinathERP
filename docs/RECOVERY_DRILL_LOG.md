# Recovery Drill Log — Adinath Agri Services ERP

Per `docs/DEPLOYMENT_PLAN.md` Section 5.3, a backup setup is **not complete** until end-to-end restoration has been executed and verified against an isolated database.

---

## Provisional Targets (Pending Staging Cloud Drill)
- **Target RPO:** ≤ 24 hours (off-site encrypted `pg_dump`); ≤ 15 minutes where managed PITR is active.
- **Target RTO:** ≤ 2 hours to provision a fresh PostgreSQL instance, restore, verify checksums/integrity, and repoint `DATABASE_URL`.

---

## Drill 1 — Local Disposable PostgreSQL Verification (Sub-Milestone 0.7 Code Gate)
- **Purpose:** Verify `pg_dump` → AES-256-GCM encryption → SHA-256 checksum verification → decryption → `pg_restore` → Phase 0 schema + `audit_logs` trigger survival.
- **Status:** Automated in `backend/tests/test_backup_restore.py` (`test_phase0_backup_and_restore_drill_on_postgres`).

---

## Drill 2 — Dedicated Staging Supabase Project Restore Drill (Sub-Milestone 0.7 Review Gate)
*(Execute once Staging Supabase project + independent S3-compatible bucket are provisioned.)*

- **Date (UTC):** `PENDING_STAGING_PROVISIONING`
- **Source Environment:** `staging` / `development` (synthetic/anonymized data only)
- **Target Environment:** Isolated Staging Supabase PostgreSQL (`sslmode=require`)
- **Off-Site S3 Bucket / Provider:** `PENDING`
- **Backup Artifact Key:** `PENDING`
- **Encrypted Size (bytes):** `PENDING`
- **Encrypted SHA-256:** `PENDING`
- **Observed Timings:**
  - Dump + Encrypt + Upload: `PENDING`
  - Download + Checksum + Decrypt + Restore + Verify (Observed RTO): `PENDING`
- **Verification Checklist:**
  - [ ] Supabase Data API / PostgREST locked down via `backend/scripts/supabase_lockdown.sql`
  - [ ] `alembic current` matches `0004_audit_logs`
  - [ ] All 14 Phase 0 tables (including `alembic_version`) present and queryable
  - [ ] `audit_logs` immutability triggers (`trg_audit_logs_no_update_delete`, `trg_audit_logs_no_truncate`) verified active after restore
  - [ ] FastAPI `/health` returns `200 OK` against restored Staging DB
