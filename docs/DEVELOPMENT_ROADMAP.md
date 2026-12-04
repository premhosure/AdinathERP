# Development Roadmap — Adinath Agri Services ERP

The ERP will be delivered incrementally across five structured phases. No phase advances to implementation until its upstream dependencies, schema design, and unresolved business confirmations for that phase are reviewed and approved.

---

## Phase Overview & Module Mapping

| Phase | Target Modules & Capabilities | Primary Milestone Goal |
| :--- | :--- | :--- |
| **Phase 0** | **23.** Business settings<br>**24.** Financial year management<br>**20.** User roles, permissions & audit logs<br>**22.** Backup & restoration<br>*+ Locations master (`locations`), Auth decision & CI/CD skeleton* | Establish secure, multi-location-ready platform, Dev/Staging/Prod pipelines, auth, RBAC, FY sequences, audit logging, and **verified backup restoration**. |
| **Phase 1** | **3.** Categories & brands<br>**6.** Unit management & conversion<br>**2.** Product management<br>**4.** Inventory & stock movements *(incl. transfers & non-sellable/quarantine status)*<br>**5.** Batch & expiry management *(incl. 90/60/30-day alerts data)* | Establish accurate catalog, multi-unit pricing, batch/expiry rules, and atomic `stock_movements` + `batch_balances` engine. |
| **Phase 2** | **11.** Suppliers & supplier ledger<br>**12.** Purchases & purchase returns<br>**9.** Customers & customer ledger<br>**7.** Sales & billing *(A4/A5 PDFs & 80mm thermal receipts)*<br>**8.** Sales returns *(invoice-linked & controlled legacy adjustments)*<br>**13.** Payments & payment allocation<br>**10.** Customer credit & outstanding *(warnings & manager overrides)*<br>*+ Daily cash-register reconciliation (cash drawer)* | Deliver full day-to-day retail buying, billing, printing, returns, credit control, party ledgers, payment allocations, and daily cash reconciliation. |
| **Phase 3** | **14.** Expenses<br>**18.** Bank management & reconciliation<br>**16.** Accounting & chart of accounts<br>**17.** GST reports & ITC management | Deliver double-entry accounting, expense tracking, bank reconciliation, and GST/ITC compliance **only after formal spec & CA review**. |
| **Phase 4** | **1.** Dashboard<br>**15.** Reports & analytics<br>**19.** CA access & document sharing *(read-only portal + downloadable compliance reports)*<br>**21.** Notifications *(90/60/30-day expiry, low stock, overdue credit, backup status)* | Deliver executive visibility, operational alerts, analytics, and controlled CA collaboration. |

---

## Module Dependency Map

```text
Phase 0: Platform & Governance
 ├── [23] Business Settings + Locations Master
 ├── [24] Financial Year Management & Document Sequences
 ├── [20] Auth, Roles, Permissions & Audit Logs
 └── [22] Backup & Restoration Runbook (Restore-Tested)
        │
        ▼
Phase 1: Catalog & Multi-Location Inventory
 ├── [3] Categories & Brands ──┐
 ├── [6] Units & Conversions ──┼──▶ [2] Product Management
 └─────────────────────────────┘         │
                                         ▼
                         [5] Batch & Expiry + [4] Stock Movements & Balances
                                         │
                                         ▼
Phase 2: Core Retail Operations
 ├── [11] Suppliers & Ledger ──▶ [12] Purchases & Purchase Returns
 ├── [9] Customers & Ledger  ──▶ [7] Sales & Billing (A4/A5 PDF, 80mm Thermal, Idempotency)
 │                                  │
 │                                  ├──▶ [8] Sales Returns & Credit Notes / Legacy Adj.
 │                                  ├──▶ [10] Credit Warnings & Manager Overrides
 │                                  └──▶ [13] Payments & Payment Allocations
 │                                            └──▶ Daily Cash-Register Reconciliation
        │
        ▼  [GATE: Formal Accounting & GST Specification + CA Review]
Phase 3: Finance, Banking & Tax Compliance
 ├── [16] Chart of Accounts & Double-Entry Journals (Reconciles with Party Subledgers)
 ├── [14] Expenses
 ├── [18] Bank Management & Reconciliation
 └── [17] GST Reports & ITC Management (Effective-Dated Rates, HSN/SAC, Place of Supply)
        │
        ▼
Phase 4: Insights, Alerts & CA Collaboration
 ├── [1] Dashboard
 ├── [15] Reports & Analytics
 ├── [21] Notifications (90/60/30-day Expiry, Low Stock, Overdue Credit)
 └── [19] CA Portal (Read-Only Access + Downloadable Compliance Reports)
```

---

## Detailed Phase Breakdown & Review Gates

### Phase 0: Platform, Security & Environments (Sub-Milestones 0.1–0.8)

Phase 0 is divided into eight strictly sequential sub-milestones. Each sub-milestone requires deliverables, verification tests, and human review before advancing:

| Sub-Milestone | Deliverables | Testing & Verification | Review Gate |
| :--- | :--- | :--- | :--- |
| **0.1 Repository Structure & Environment Setup** | Initialize `backend/` and `frontend/` skeletons, `.env.example` templates, gitignore rules, Ruff/ESLint/Prettier configs, and explicit `development` / `staging` / `production` config conventions. | Lint/format checks pass; frontend builds cleanly; zero secrets in repo. | Approve folder layout and tooling baseline. |
| **0.2 Database Connection & Configuration Foundation** | Configure Windows Docker Desktop + Docker Compose local PostgreSQL 15+ for development/testing, SQLAlchemy 2.x engine/session factory, TLS-enabled `DATABASE_URL` settings, Alembic setup, and `/health` DB connectivity endpoint. | Disposable/local Docker PostgreSQL `pytest` suite validates connection pooling, transaction rollback helper, and initial Alembic migration execution (zero production data). | Approve DB config, Docker Compose dev DB, and Alembic workflow. |
| **0.3 Authentication Strategy Evaluation** | Formal written evaluation comparing Managed Auth vs. Backend-Managed Auth across portability, RBAC coupling, session revocation, and Dev/Staging parity; finalize `ADR-008`. | Security checklist review against `docs/SECURITY_PLAN.md` (credential isolation, PostgREST/Data API lockdown). | Explicit approval of chosen Auth strategy before writing auth code. |
| **0.4 Roles & Permissions Foundation** | Implement chosen auth flow, `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `idempotency_keys`, session/token handling, and RBAC dependency guards. | Unit + PostgreSQL integration tests for login, token rotation/revocation, RBAC `401`/`403` enforcement, and idempotency key persistence. | Approve auth & RBAC implementation. |
| **0.5 Business Settings, Location & Financial-Year Foundation** | Implement `businesses`, `locations` (seed initial single active shop/godown), `financial_years`, and `document_sequences` (concurrency-safe sequence generator). | PostgreSQL concurrency tests for `document_sequences` uniqueness and FY/location scoping; UI smoke test for settings/locations. | Approve Phase 0 master settings & sequence logic. |
| **0.6 Audit Infrastructure** | Implement `audit_logs` schema, DB-level `REVOKE UPDATE, DELETE, TRUNCATE` permissions for the app DB role, secret-redaction sanitizer, and audit helper service. | Integration tests proving audit insertion succeeds, DB role cannot update/delete audit rows, and secrets/tokens are stripped from payloads. | Approve audit enforcement & redaction tests. |
| **0.7 Backup Infrastructure & Recovery Testing** | Provision the dedicated **Staging Supabase project** (separate DB, credentials, and configuration; synthetic/anonymized data only), automated provider backups + independent encrypted off-site `pg_dump` job, checksum logging, and Staging restore script for the Phase 0 database. | **Phase 0 Infrastructure Restore Test:** create encrypted backup, upload/retrieve from independent storage, restore to isolated Staging Supabase DB, verify `alembic current` and Phase 0 tables, and record observed RPO/RTO timings. *(Full stock/invoice/ledger integrity checks are added in Phases 1–3.)* | Approve Staging Supabase setup and verified restore drill log. |
| **0.8 Phase 0 Review & Approval** | End-to-end Phase 0 documentation alignment, CI green status (including disposable/local Docker PostgreSQL Alembic round-trip test), and Staging verification summary. *(Production Supabase project remains unprovisioned until preparing for live release.)* | Full Phase 0 CI test suite + Staging smoke check pass. | **Final Phase 0 Sign-Off** before starting Phase 1. |

### Phase 1: Catalog, Units & Batch Inventory
- **Scope:**
  - Categories, brands, units, conversion factors, and products (configurable batch/expiry flags, multi-unit pricing, HSN placeholder).
  - Batch master (`product_batches`) with manufacturing/expiry dates and configurable **90 / 60 / 30-day** near-expiry thresholds.
  - Atomic inventory engine: append-only `stock_movements`, transactional `batch_balances`, concurrent row initialization/locking, and `SELLABLE` / `QUARANTINE` / `DAMAGED` / `EXPIRED` stock statuses.
  - Inter-location stock transfers (for future additional godowns/shops) and controlled stock adjustments.
- **Unresolved Confirmations Required Before Phase 1:** `Q4` (expired stock exit rules), `Q10` (cost-floor warnings).
- **Exit Criteria:** Concurrency tests prove zero negative stock and 100% balance-to-movement reconciliation across parallel transactions.

### Phase 2: Trade, Credit, Billing & Cash Register
- **Scope:**
  - Supplier master, purchase entry, batch inwarding, and purchase returns/debit notes.
  - Customer master, credit limits, credit warning & manager-override workflow (audited).
  - Sales & billing UI (responsive for desktop/tablet/mobile), barcode/SKU lookup, employee discount limits, expired-batch blocking, idempotency protection, FY-scoped invoice numbering, and **A4/A5 PDF + 80mm thermal receipt** generation.
  - Sales returns: invoice-linked returns (restocking to `SELLABLE` or `QUARANTINE`/`DAMAGED`) and permission-gated legacy adjustments.
  - Payments & allocations (Cash, UPI, Bank, Credit, partial/advance payments) + single-source-of-truth `party_ledger_entries`.
  - **Daily cash-register reconciliation:** shift open/close float, cash sales/refunds/expenses, bank/safe drops, expected vs. counted cash variance.
- **Unresolved Confirmations Required Before Phase 2:** `Q1`, `Q3`, `Q6`, `Q7`, `Q8`, `Q9`.
- **Exit Criteria:** End-to-end purchase → sale → return → payment → cash-close flows pass PostgreSQL concurrency, idempotency, and ledger reconciliation tests.

### Phase 3: Accounting, Banking & GST Compliance
- **Mandatory Pre-Phase Gate:**
  - Complete and approve a dedicated **Accounting & GST Specification Document** covering GST registration type, HSN/SAC mapping, effective-dated tax rates, CGST/SGST/IGST rules, place of supply, inclusive/exclusive math, invoice rounding, credit/debit note tax reversals, ITC rules, and Chart of Accounts mapping.
  - Conduct **CA Review** of the specification before writing any Phase 3 code.
- **Scope:**
  - Chart of Accounts, automated double-entry journal posting for sales/purchases/returns/payments/expenses, and subledger-to-GL control-account reconciliation.
  - Expense vouchers and bank account/statement reconciliation.
  - GSTR-1 / GSTR-3B preparation reports and ITC registers.
- **Exit Criteria:** Trial balance balances (`Debits == Credits`), AR/AP control accounts match party subledgers to the paisa, and CA validates sample output.

### Phase 4: Dashboards, Alerts & CA Portal
- **Scope:**
  - Role-appropriate operational & financial dashboards.
  - Notification engine surfacing **90 / 60 / 30-day near-expiry alerts**, low-stock alerts, overdue credit reminders, and backup health alerts.
  - **CA Portal:** restricted, read-only login scoped by financial year + authorized downloadable compliance report bundles (GSTR summaries, sales/purchase registers, party ledgers, trial balance, voucher attachments).
  - Analytics reports (stock valuation, batch aging, product/brand margins, customer aging).
- **Unresolved Confirmations Required Before Phase 4:** `Q5`, `Q11`.
- **Exit Criteria:** Security review confirms CA role cannot mutate operational data or access restricted admin settings; reports match underlying ledgers.
