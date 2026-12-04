# Architecture Decision Records (ADRs) — Adinath Agri Services ERP

This file records key architectural and engineering decisions, their rationale, and any deferred decision gates.

---

## ADR-001: Modular Monolith Backend with FastAPI, SQLAlchemy 2 & Alembic
- **Status:** `ACCEPTED`
- **Context:** The ERP spans 24 closely coupled domains (inventory, billing, returns, party ledgers, cash register, accounting, GST) requiring strong ACID guarantees across operations.
- **Decision:** Build a single **Modular Monolith** in Python using FastAPI, SQLAlchemy 2.x, Pydantic v2, and Alembic, structured into isolated domain modules (`router → service → repository/models`).
- **Consequences:** Enables single-transaction consistency across stock, invoice numbering, idempotency, and ledgers while avoiding premature microservices complexity.

## ADR-002: React + JavaScript + Vite Responsive SPA Frontend
- **Status:** `ACCEPTED`
- **Context:** Staff and the owner need responsive access across shop desktops, tablets, and mobile browsers without TypeScript build overhead initially.
- **Decision:** Build a responsive React SPA using JavaScript and Vite, communicating exclusively with FastAPI over HTTPS.
- **Consequences:** Clean separation of UI and server logic; zero database credentials or business-rule authority in the browser.

## ADR-003: Cloud PostgreSQL (Supabase for Staging/Prod) & Local Docker Dev with Portability
- **Status:** `ACCEPTED`
- **Context:** All live devices must share one centralized cloud PostgreSQL database without permanent `localhost` or vendor lock-in, while local development and automated tests need repeatable, isolated PostgreSQL instances without touching cloud or production data.
- **Decision:** Standardize on PostgreSQL 15+ accessed strictly by FastAPI via SQLAlchemy 2.x, Alembic migrations, and standard `DATABASE_URL`—never exposing database credentials or Supabase service-role credentials to the frontend. Use **Docker Desktop + Docker Compose** for local `development` PostgreSQL and repeatable dev services (Docker must **not** become a production database dependency). Use separate dedicated **Supabase** projects for `staging` (established at Sub-Milestone `0.7`) and `production` (provisioned only when preparing for live release). Disable/lock down direct browser PostgREST/Data API access.
- **Consequences:** Migration to AWS RDS, Google Cloud SQL, Neon, or self-hosted PostgreSQL requires only changing environment configuration and restoring a `pg_dump`, while local development remains fast, repeatable, and isolated.

## ADR-004: Multi-Location Schema Readiness from Day 1
- **Status:** `ACCEPTED`
- **Context:** Adinath Agri Services starts with one shop/godown, but future warehouses or branches must not require a destructive schema rewrite.
- **Decision:** Include a `locations` entity (`SHOP`, `WAREHOUSE`, `GODOWN`) in Phase 0 and scope all `stock_movements`, `batch_balances`, invoices, transfers, and cash sessions by `location_id`.
- **Consequences:** Minimal initial UI overhead (defaults to the single active location) while enabling multi-godown transfers cleanly later.

## ADR-005: Append-Only `stock_movements` + Transactional `batch_balances` Projection
- **Status:** `ACCEPTED`
- **Context:** Querying full movement history on every billing line does not scale, while updating a balance column alone loses auditability and risks negative-stock races.
- **Decision:** Record every physical stock change in immutable `stock_movements` and update `batch_balances` (keyed by `(location_id, product_id, batch_id, stock_status)`) in the same DB transaction using atomic upsert initialization (`INSERT ... ON CONFLICT DO NOTHING`) followed by `SELECT ... FOR UPDATE`. Segregate `SELLABLE`, `QUARANTINE`, `DAMAGED`, and `EXPIRED` statuses.
- **Consequences:** Guarantees concurrency-safe stock accuracy—even when a new batch balance row does not yet exist—while maintaining 100% movement-to-balance reconcilability.

## ADR-006: Idempotency Keys, Concurrency-Safe Sequences & Single-Source Party Ledgers
- **Status:** `ACCEPTED`
- **Context:** Unstable retail internet connections can cause duplicate billing/payment retries, and concurrent billing must never produce duplicate invoice numbers or conflicting outstanding balances.
- **Decision:** Require `Idempotency-Key` on critical mutations (persisted atomically with the business transaction and protected against stale expired-key replay), generate FY-scoped invoice numbers from row-locked `document_sequences` keyed by `(business_id, financial_year_id, document_type, location_id)` (nullable `location_id` unless per-location numbering is confirmed) backed by DB uniqueness on posted documents, enforce allocation limits under row locks on payments/invoices, and maintain `party_ledger_entries` atomically from authoritative documents with standardized reversal lineage.
- **Consequences:** Eliminates double-billing, over-allocation, duplicate reversals, and subledger drift, and prepares AR/AP balances for 1:1 General Ledger reconciliation.

## ADR-007: Formal Specification & CA Review Gate for Accounting and GST
- **Status:** `ACCEPTED`
- **Context:** Indian GST rules (registration type, HSN/SAC, effective-dated rates, CGST/SGST/IGST, place of supply, inclusive/exclusive math, ITC eligibility, rounding) and double-entry accounting carry legal compliance risks if guessed.
- **Decision:** Defer all GST calculation logic and double-entry journal implementation until a formal Accounting & GST Specification is documented, reviewed with the CA, and explicitly approved.
- **Consequences:** Prevents costly tax rework and ensures Phase 1–2 schemas carry clean placeholders without premature hardcoded tax logic.

## ADR-008: Authentication Implementation Choice (Backend-Managed Auth)
- **Status:** `ACCEPTED` (Sub-Milestone 0.3 Evaluation Gate Approved)
- **Context:** Auth can be handled either via a managed provider (Option A: Supabase Auth) or backend-managed authentication (Option B: FastAPI + Argon2id + short-lived JWT access tokens + HttpOnly rotating refresh cookies). The ERP uses Docker Compose local PostgreSQL in `development`, dedicated Supabase projects in `staging`/`production`, private admin-provisioned staff/CA accounts, and strict RBAC/location/CA FY controls inside PostgreSQL.
- **Decision:** Adopt **Option B — Backend-Managed Auth** inside FastAPI + PostgreSQL:
  - Password hashing with **Argon2id** (never plaintext or weak hashes).
  - Short-lived signed JWT access tokens (~15 min) paired with **`HttpOnly`, `Secure` (HTTPS), `SameSite=Lax` refresh cookies** backed by a PostgreSQL session/token-family table supporting **refresh token rotation, reuse detection, explicit logout, and admin-triggered "revoke all sessions"**.
  - Per-IP and per-account login rate limiting / temporary lockout, plus audit logging for all auth events.
  - Complete **credential isolation**: zero Supabase URLs, `anon` keys, or service-role credentials ever exposed to React, with Supabase Data API / PostgREST disabled or locked down via deny-all RLS.
- **Consequences:** Identical auth behavior across `development` (Docker Postgres), `staging`, and `production`; unified ACID transactions across identity, RBAC, sessions, and `audit_logs`; zero auth-provider lock-in. The backend team owns password-reset, rate-limiting, and token-rotation implementation and testing in Sub-Milestone 0.4.

## ADR-009: Three-Environment Isolation, Provisioning Gates & Restore-Tested Backups
- **Status:** `ACCEPTED`
- **Context:** Testing migrations or dev features against live data risks financial corruption; sharing staging/production credentials risks lateral compromise; untested backups create false confidence, and recovery SLAs depend on actual hosting infrastructure.
- **Decision:** Maintain three explicit configurations (`development`, `staging`, `production`) with independent environment variables and credentials:
  1. **`development`:** Local Docker Desktop + Docker Compose PostgreSQL for local dev and `pytest` unit/integration/transaction tests (never production data; Docker is never a production DB dependency).
  2. **`staging`:** Dedicated Supabase project (separate DB, credentials, and configuration) established during **Sub-Milestone 0.7** for backup/restore drills, migration validation, acceptance testing, and release verification using synthetic or anonymized data only.
  3. **`production`:** Separate Supabase project provisioned **only** when preparing for the live release, never sharing staging credentials or DB access, restricted to authorized administrators, and protected by verified backups, recovery procedures, monitoring, SSL, and access controls prior to launch.
  Combine provider backups with independent off-site encrypted `pg_dump` backups, require an initial Phase 0 Staging restoration test (expanding to business-data integrity checks in later phases), treat RPO/RTO figures as provisional targets until validated by testing, and prohibit destructive Alembic downgrades against Production.
- **Consequences:** Higher operational discipline, zero credential overlap across environments, safer Production migrations, and empirically verified disaster-recovery procedures.
