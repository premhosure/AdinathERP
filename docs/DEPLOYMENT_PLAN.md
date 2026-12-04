# Deployment Plan — Adinath Agri Services ERP

## 1. Deployment Principles

1. **Independent Layer Deployment:** Frontend, Backend, and Database deploy, scale, and roll back independently.
2. **Cloud-Provider Portability:** Standard Docker containers for the application runtime, standard PostgreSQL (`DATABASE_URL`) accessed via SQLAlchemy + Alembic, and S3-compatible object storage keep the ERP free from single-vendor lock-in. Docker Desktop + Docker Compose are used for local development and testing only—**Docker must not become a production database dependency**.
3. **Explicit Three-Environment Isolation:** **`development`**, **`staging`**, and **`production`** maintain explicit configurations with independent environment variables, credentials, databases, domains, and object-storage buckets. Staging and Production credentials/databases are never shared.
4. **No Localhost Dependency in Staging/Production:** Staging and Production run fully online on dedicated Supabase PostgreSQL projects so authorized desktop, tablet, and mobile devices access the centralized backend and database.

---

## 2. Cloud Topology

```text
[Authorized Browsers: Desktop / Tablet / Mobile]
        │  HTTPS
        ▼
[Frontend CDN: Vercel or Static CDN]
  • Serves React + Vite static bundle
  • Env: VITE_API_BASE_URL only (zero DB or storage secrets)
        │  HTTPS (Strict CORS + Auth + Idempotency-Key)
        ▼
[Backend Service: Containerized FastAPI]
  • Hosted on Render / Railway / Fly.io / Cloud Run (portable Dockerfile)
  • Runs Alembic migrations in controlled release step
  • Env: DATABASE_URL, AUTH secrets, STORAGE keys
        │                                  │
        ▼ TLS Pooled Connection            ▼ Signed URLs / S3 API
[Cloud PostgreSQL]                 [S3-Compatible Object Storage]
  • Supabase PostgreSQL initially    • Invoice PDFs & supplier bills
  • Direct public Data API locked    • CA compliance bundles
                                     • Independent encrypted DB backups
```

---

## 3. Environment Separation

| Aspect | `development` | `staging` | `production` |
| :--- | :--- | :--- | :--- |
| **Purpose** | Local coding & automated `pytest` unit/integration/transaction suites | Established at **Sub-Milestone 0.7** for backup/restore drills, migration validation, acceptance testing, & release verification | Live Adinath Agri Services business operations (provisioned **only** when preparing for live release) |
| **Database** | Windows **Docker Desktop + Docker Compose** local PostgreSQL 15+ *(never a prod DB dependency)* | Dedicated **Staging Supabase project** (separate DB, credentials, & config) | Separate **Production Supabase project** (never shares staging credentials or DB access) |
| **Data Policy** | Synthetic test fixtures only (never production data) | Synthetic or anonymized data only | Real business transactions only (zero demo/mock data) |
| **Frontend Host** | Local Vite dev server (`localhost`; zero DB or Supabase service-role credentials) | Staging preview URL (e.g., `staging-erp...`) | Production custom HTTPS domain |
| **Backend Host** | Local FastAPI / Uvicorn + Docker Compose dev services | Staging FastAPI container service | Production FastAPI container service (TLS + strict CORS) |
| **Secrets & Access** | Local `.env` (gitignored), independent dev credentials | Independent Staging secret store & credentials | Independent Production secret store, restricted to authorized admins; backups, recovery, monitoring, SSL & access controls verified pre-launch |

---

## 4. CI/CD & Release Workflow

1. **Pull Request Checks:**
   - Backend: Ruff lint/format check, `pytest` unit + PostgreSQL integration suite, Alembic migration round-trip check against **disposable test databases only**.
   - Frontend: ESLint, Prettier check, Vite production build check.
2. **Staging Deployment:**
   - Merging to staging/main builds backend container + frontend bundle.
   - Run `alembic upgrade head` against Staging DB, run smoke checks, and verify UI flows.
3. **Production Deployment & Migration Safety:**
   - Explicit manual promotion/approval gate.
   - Take a verified pre-migration Production snapshot before applying `alembic upgrade head`.
   - **Never run destructive Alembic downgrades against Production** where dropping tables or columns could destroy real business data. Production schema recovery must use a reviewed **forward-fix migration** (validated in Staging first) or **restoration from the pre-migration backup snapshot**.
   - Deploy backend container, verify `/health` and DB connectivity, then publish frontend bundle.

---

## 5. Backup & Disaster Recovery Plan

### 5.1 Dual-Layer Backup Strategy
1. **Provider-Managed Backups:** Automated daily PostgreSQL snapshots and Point-in-Time Recovery (PITR) on the managed database host (Supabase or equivalent).
2. **Independent Off-Site Encrypted Backups:**
   - Scheduled automated `pg_dump --format=custom` job running securely on the backend/CI runner.
   - Compressed and encrypted (e.g., `age` or GPG) before upload.
   - Stored in an **independent cloud object storage bucket** (separate account/provider from the primary DB host) with retention tiers (e.g., 7 daily, 4 weekly, 12 monthly).

### 5.2 Provisional Recovery Targets (Pending Provider & Drill Validation)
- **Target RPO (Recovery Point Objective):** ≤ 24 hours via independent off-site encrypted dump; ≤ 15 minutes where managed PITR is enabled on the selected plan.
- **Target RTO (Recovery Time Objective):** ≤ 2 hours to provision a fresh PostgreSQL instance, restore the backup, verify checksums/reconciliation, and repoint `DATABASE_URL`.
- **No Premature Guarantees:** These figures are **provisional targets**, not guaranteed SLAs. Actual achievable RPO and RTO must be validated against the chosen cloud provider's capabilities, pricing tier, and observed timings from Staging restoration drills.

### 5.3 Mandatory Restoration Testing Policy (Phased Verification)
> **Operational Rule:** A backup configuration is **not considered complete** until an actual restoration has been tested end-to-end.

**Phase 0 — Initial Infrastructure Backup & Restoration Test (Sub-Milestone 0.7):**
1. Provision the dedicated **Staging Supabase project** with its own PostgreSQL database, credentials, and configuration (never touch Production or share credentials).
2. Execute the automated `pg_dump --format=custom` backup, compress and encrypt it, and upload it to the **independent off-site object storage bucket**.
3. Retrieve the encrypted artifact, verify its SHA-256 checksum, decrypt it, and restore via `pg_restore` into the isolated Staging Supabase database.
4. Verify `alembic current` matches expected head and Phase 0 tables (`businesses`, `locations`, `financial_years`, `users`, `roles`, `permissions`, `audit_logs`) are intact and queryable.
5. Record actual backup size, retrieval time, restore duration, and observed RPO/RTO metrics in the recovery log.

**Phases 1–3+ — Progressive Business-Data Integrity Restoration Checks:**
As inventory, sales, purchases, payments, and ledger modules are implemented, extend the automated post-restore verification script executed on Staging drills to also assert:
- `batch_balances.quantity_on_hand == SUM(stock_movements.base_quantity_delta)` across all locations, batches, and stock statuses (plus zero net delta on status-transfer pairs).
- `invoice.paid_amount + invoice.balance_due == invoice.total_amount` and `SUM(ACTIVE payment_allocations) <= payment.amount`.
- `party_ledger_entries` balances match open documents minus unallocated advances (and GL control accounts once Phase 3 is live).
