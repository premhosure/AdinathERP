# Security Plan — Adinath Agri Services ERP

## 1. Security Principles

1. **Zero Database Exposure to Public Internet or Browser:** PostgreSQL is accessed exclusively by the FastAPI backend via SQLAlchemy over TLS. Browser clients never hold database connection strings, Supabase service-role credentials, `anon` keys for direct table access, or storage admin credentials.
2. **Backend-Enforced Authority:** Authentication, RBAC permissions, discount limits, credit overrides, pricing, tax math, and stock checks are validated strictly on the server.
3. **Least Privilege & Read-Only CA Isolation:** Every role receives only the permissions needed for its job; Chartered Accountant (CA) access is read-only and scoped by financial year.
4. **Immutable Audit Trail:** Sensitive operations and overrides cannot be silently erased.

---

## 2. Authentication Strategy Evaluation (Sub-Milestone 0.3 Gate — Approved)

Before implementing authentication in Phase 0, the project evaluated Option A vs. Option B against portability, RBAC coupling, session revocation, Dev/Staging/Prod parity, and credential isolation (`docs/DECISIONS.md` — `ADR-008`):

| Evaluation Criterion | Option A: Managed Auth (e.g., Supabase Auth) *(Declined)* | Option B: Backend-Managed Auth *(Accepted)* |
| :--- | :--- | :--- |
| **Cloud Portability** | Moderate lock-in to provider auth API/JWT issuer unless abstracted | **High portability** — runs identically on any cloud host or local PostgreSQL |
| **RBAC & Custom Claims** | Custom permissions, discount caps, location scope, and CA FY limits still live in ERP PostgreSQL, causing dual-store sync | **Unified** — user identity, roles, permissions, sessions, and audit live in one ACID DB |
| **Dev/Staging Parity** | Local Docker Compose PostgreSQL does not include Supabase Auth unless running a full local Supabase stack | **Identical** — exact same FastAPI auth code across `development`, `staging`, and `production` |
| **Session Revocation** | Requires extra sync/checks for immediate access revocation on lost shop devices | **Instant** — server-side refresh session families revoke immediately |
| **Maintenance Burden** | Provider handles email/MFA/password reset flows | Team owns Argon2id hashing, token rotation/reuse detection, reset flows, and rate limiting |
| **Credential Isolation** | Risk of exposing Supabase keys in React or bypassing FastAPI via Data API | **Zero external auth keys exposed to browser**; PostgREST/Data API stays locked down |

> **Status:** `ACCEPTED (Option B — Backend-Managed Auth)` — Approved in Sub-Milestone `0.3` (`ADR-008`). Authorization, RBAC, session revocation, and business-rule enforcement live 100% inside FastAPI + PostgreSQL.

---

## 3. Session Security & Credential Storage

- **Password Storage:** Argon2id (primary) with strong memory/time parameters; minimum password length and complexity checks.
- **Session & Token Design:**
  - Short-lived access tokens (e.g., 15 minutes).
  - Refresh tokens stored in **`HttpOnly`, `Secure`, `SameSite=Lax` (or `Strict`) cookies** with server-side session tracking and **refresh token rotation + reuse detection** (revoking the token family on suspected theft).
  - Explicit logout and admin-triggered "revoke all sessions" support (critical if a shop phone/tablet is lost or stolen).
- **Brute-Force Protection:** Per-IP and per-account rate limiting + exponential backoff/temporary lockout on failed login attempts.
- **Secrets Management:** All signing keys, database URLs, and object-storage credentials stored strictly in backend environment variables / cloud secret managers—never in `.env` files committed to Git and never prefixed with `VITE_`.

---

## 4. Database & Supabase Isolation

When using Supabase PostgreSQL for `staging` and `production`:
- **Disable or lock down Supabase Data API / PostgREST** for all ERP tables (or enforce deny-all Row-Level Security with no `anon`/`authenticated` PostgREST grants) so data cannot be queried outside FastAPI.
- Connect FastAPI using TLS (`sslmode=require`) via a dedicated least-privilege database role, and keep Supabase service-role credentials strictly out of the frontend.
- Restrict database and admin access to authorized administrators via SSL, IP allowlists / private networking where supported by the hosting tier, and pre-launch access controls.
- Maintain independent configurations, environment variables, and credentials across **`development`** (local Docker Compose PostgreSQL, never production data), **`staging`** (dedicated Supabase project established at Sub-Milestone `0.7`, synthetic/anonymized data only), and **`production`** (separate Supabase project provisioned only when preparing for live release, never sharing staging credentials or DB access).

---

## 5. Role-Based Access Control (RBAC) & Special Controls

### Planned Baseline Roles (Configurable)
- **Owner / Super Admin:** Full operational, settings, location, financial year, user management, override, and reversal permissions.
- **Shop Manager:** Inventory adjustments, purchase entry, credit limit overrides, higher discount caps, cash-register verification, sales returns/legacy adjustments (as permitted).
- **Billing / Counter Staff:** Sales billing within configured discount caps, basic customer lookup, payment collection; **blocked** from deleting/reversing posted bills, overriding credit limits, altering cost prices, or viewing sensitive profit/admin settings.
- **Inventory / Godown Clerk:** Purchase inwarding, batch entry, stock transfers, quarantine tagging; no financial settings or invoice deletion.
- **Chartered Accountant (CA):** **Restricted, read-only role by default:**
  - Can access only approved CA portal views (Trial Balance, GSTR summaries, Sales/Purchase registers, Party ledgers, Bank reconciliation summaries, and authorized downloadable compliance reports) scoped to assigned financial year(s).
  - Cannot create, edit, approve, or reverse operational transactions, manage users, or alter business settings.

### High-Risk Action Controls
- **Credit Limit Override:** Requires Manager/Owner permission + mandatory reason, logged to `audit_logs`.
- **Legacy / Unlinked Returns:** Restricted to Manager/Owner permission + mandatory reason.
- **Employee Discounts:** Server validates line and bill discounts against the authenticated user's role limit.
- **Invoice / Payment Reversals:** Restricted permission + mandatory reason + immutable reversal record.

---

## 6. Immutable Audit Logging

`audit_logs` records every security- and finance-critical event:
- Authentication events (logins, failed attempts, password resets, session revocations).
- User, role, permission, location, and financial-year configuration changes.
- Sales/purchase postings, reversals, legacy adjustments, stock adjustments, and quarantine/status moves.
- Credit limit overrides, expired-stock blocks/overrides (if ever enabled), and backup/restore triggers.
- CA portal access and compliance report downloads.

Each audit entry captures: `actor_user_id`, `action`, `entity_type`, `entity_id`, `reason`, `before_state`, `after_state`, `ip_address`, `user_agent`, and UTC `created_at`.

### Audit Enforcement, Retention & Secret Redaction
- **Database Role Enforcement:** The ordinary runtime application PostgreSQL role is granted `SELECT` and `INSERT` only on `audit_logs`, with `UPDATE`, `DELETE`, and `TRUNCATE` explicitly revoked (`REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM erp_app_role;`), backed by a defensive DB `BEFORE UPDATE OR DELETE` trigger blocking mutations. Only a separate privileged migration role (unused by the running web app) manages schema DDL.
- **Retention & Restricted Access:** Audit logs are retained for at least the statutory tax/business audit period (e.g., 8+ years, archived/partitioned by year as volume grows) and never casually purged. Read access to audit logs is restricted strictly to the Owner / authorized Admin audit-viewer permission, with zero mutation endpoints exposed via API.
- **Zero-Secret Logging Rule:** Passwords, password hashes, JWT access/refresh tokens, session identifiers, API keys, OTPs, and database/storage credentials must **never** be logged in `before_state`, `after_state`, `reason`, or application error logs. An explicit audit sanitizer/redactor strips sensitive fields before persistence.

---

## 7. API & Frontend Hardening

- **CORS:** Strict origin allowlist matching only the exact deployed frontend domain(s) (no `*` wildcard with credentials).
- **Input Validation:** Strict Pydantic v2 schemas rejecting unknown fields where appropriate, enforcing decimal bounds, and sanitizing filenames for uploads/PDFs.
- **SQL Injection Prevention:** Parameterized SQLAlchemy ORM/Core queries only—never string-formatted SQL.
- **Security Headers:** HTTPS enforcement (HSTS), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and CSP on frontend hosting.
- **Error Handling:** Generic sanitized error messages to clients; detailed structured logs with correlation IDs on the backend only (no stack traces or SQL errors leaked to users).
