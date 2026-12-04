# System Architecture — Adinath Agri Services ERP

## 1. Architectural Style

The system uses a **Three-Tier Modular Monolith** architecture:

```text
┌─────────────────────────────────────────────────────────────┐
│  Client Layer (Desktop / Tablet / Mobile Browsers)          │
│  React + JavaScript + Vite SPA (Responsive UI)              │
│  • Communicates exclusively with FastAPI over HTTPS         │
│  • Holds NO DB or Supabase service-role credentials         │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTPS (JSON / PDF / Idempotency-Key)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  Application Layer (Stateless Containerized FastAPI)        │
│  Modular Monolith (Routers → Services → Repositories)       │
│  • Owns business logic, auth, authorization & DB access     │
│  • SQLAlchemy 2.x + Alembic version-controlled migrations   │
│  • Auth, RBAC, Audit Logs, Idempotency                      │
│  • Locations, Catalog, Units, Inventory Engine              │
│  • Sales, Purchases, Returns, Payments, Cash Register       │
│  • Accounting, GST (Gate), Reports, CA Portal               │
└──────────────────────────┬──────────────────────────────────┘
                           │ TLS Pooled Connection (DATABASE_URL)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  Data & Storage Layer                                       │
│  • PostgreSQL 15+ (Local Docker Compose in dev; separate    │
│    dedicated Supabase projects in staging & production)     │
│  • S3-Compatible Object Storage (PDFs, bills, encrypted     │
│    backups via backend-signed URLs)                         │
└─────────────────────────────────────────────────────────────┘
```

### Why Modular Monolith?
- **ACID Transactions Across Domains:** Creating a sales invoice must atomically validate credit, lock batch balances, insert stock movements, generate an invoice number, record a party ledger entry, and store an idempotency record—all in one database transaction.
- **Operational Simplicity:** Single backend deployment, single Alembic migration history, zero distributed-transaction failure modes, and clean internal module boundaries for maintainability.

---

## 2. Backend Module Structure

Each domain lives in `backend/app/modules/<domain>/` with strict layering:

- `router.py`: HTTP routing, Pydantic request/response validation, RBAC permission dependencies, and idempotency header extraction.
- `service.py`: Authoritative business logic, state transitions, cross-module coordination, and explicit transaction boundaries.
- `models.py`: SQLAlchemy 2.x ORM models and database constraints.
- `schemas.py`: Pydantic v2 input/output contracts.
- `repository.py`: Focused SQLAlchemy query and row-locking primitives.

**Cross-module rule:** Modules communicate through explicit Python service interfaces—never by mutating another module's tables directly outside defined service boundaries.

---

## 3. Multi-Location Architecture

- A `locations` master table represents physical/logical stock-holding sites (`SHOP`, `WAREHOUSE`, `GODOWN`).
- **Initial State:** One default active shop/godown is configured during Phase 0 Business Setup.
- **Schema Enforcement:** Every inventory movement, balance row, purchase receipt, sales dispatch, return, and stock adjustment carries a non-null `location_id`.
- **Stock Transfers:** Moving stock between locations uses a dedicated transfer workflow that writes a paired `TRANSFER_OUT` movement at the source location and `TRANSFER_IN` movement at the destination location (with optional in-transit tracking when multi-location operations begin).

---

## 4. Inventory Consistency & Concurrency Model

### 4.1 Immutable Source + Transactional Projection
- **`stock_movements` (Source of Truth):** Append-only log recording every physical stock change (`PURCHASE_IN`, `SALE_OUT`, `SALES_RETURN_IN`, `PURCHASE_RETURN_OUT`, `TRANSFER_OUT`, `TRANSFER_IN`, `STATUS_TRANSFER_OUT`, `STATUS_TRANSFER_IN`, `ADJUSTMENT`, `EXPIRED_WRITE_OFF`, `DAMAGED_WRITE_OFF`, `REVERSAL`). Rows are never updated or deleted.
- **`batch_balances` (Current-Balance Projection):** Stores current `quantity_on_hand` keyed uniquely by `(location_id, product_id, batch_id, stock_status)`.
- **Stock Status Segregation:** Each movement and balance carries a `stock_status` (`SELLABLE`, `QUARANTINE`, `DAMAGED`, `EXPIRED`). Sales billing queries **only** `SELLABLE` non-expired stock; damaged or questionable returns land in `QUARANTINE` or `DAMAGED` so they cannot be resold accidentally.

### 4.2 Inventory Status Transitions & Reconciliation
- **Quantity-Preserving Status Transfers:** Moving stock between statuses (e.g., `SELLABLE` → `QUARANTINE`, `QUARANTINE` → `SELLABLE` after inspection, or `SELLABLE`/`QUARANTINE` → `DAMAGED` or `EXPIRED`) **must never silently change or overwrite quantities**. Within **one ACID transaction**, the service:
  1. Locks both `(location_id, product_id, batch_id, from_status)` and `(location_id, product_id, batch_id, to_status)` balance rows in deterministic order.
  2. Writes a paired `STATUS_TRANSFER_OUT` (`-Q` on `from_status`) and `STATUS_TRANSFER_IN` (`+Q` on `to_status`) in `stock_movements` linked by a shared `paired_movement_group_id` and mandatory `reason`.
  3. Updates both `batch_balances` rows so the net change across all statuses for `(location_id, product_id, batch_id)` is strictly **zero** ($\sum \Delta = 0$).
- **Physical Exit Rules:** Total physical stock across all statuses decreases only via explicit outward or disposal transactions (`SALE_OUT`, `PURCHASE_RETURN_OUT`, `EXPIRED_WRITE_OFF`, `DAMAGED_WRITE_OFF`, or permission-restricted `ADJUSTMENT`).
- **Two-Level Reconciliation:** Reconciliation checks validate both **(a)** every per-status `batch_balances.quantity_on_hand` equals `SUM(stock_movements.base_quantity_delta)` for that status, and **(b)** status-transfer movement pairs sum to zero across statuses so physical stock cannot be silently created or destroyed.

### 4.3 Handling Concurrency When the Balance Row Does Not Yet Exist
A classic race condition occurs when two concurrent transactions receive stock for a brand-new `(location_id, product_id, batch_id, stock_status)` tuple that has no row in `batch_balances` yet (`SELECT ... FOR UPDATE` locks zero rows if the row does not exist).

To guarantee strict consistency without duplicate-key crashes or lost updates:

1. **Step 1 — Atomic Row Initialization:** Inside the transaction, execute an idempotent insert-if-absent:
   ```sql
   INSERT INTO batch_balances (location_id, product_id, batch_id, stock_status, quantity_on_hand)
   VALUES (:location_id, :product_id, :batch_id, :stock_status, 0)
   ON CONFLICT (location_id, product_id, batch_id, stock_status) DO NOTHING;
   ```
   *(Using PostgreSQL 15+ `UNIQUE NULLS NOT DISTINCT` or a canonical non-null/partial unique index so non-batched products lock identically.)*
2. **Step 2 — Exclusive Row Lock:** Immediately execute:
   ```sql
   SELECT id, quantity_on_hand
   FROM batch_balances
   WHERE location_id = :location_id
     AND product_id = :product_id
     AND batch_id IS NOT DISTINCT FROM :batch_id
     AND stock_status = :stock_status
   FOR UPDATE;
   ```
   If two concurrent transactions attempt Step 1 simultaneously, the second waits for the first to commit/rollback on the unique index, then acquires the `FOR UPDATE` lock in Step 2 on the committed row.
3. **Step 3 — Validate & Apply:** Verify `quantity_on_hand + delta >= 0` (blocking negative stock), insert the `stock_movements` row, and update `batch_balances.quantity_on_hand`.
4. **Deadlock Prevention:** When a multi-line invoice or transfer locks multiple `(location_id, product_id, batch_id, stock_status)` rows, always acquire locks in a deterministic sorted order by `(location_id, product_id, batch_id, stock_status)`.

---

## 5. Transaction Safety, Idempotency & Numbering

### 5.1 Idempotency Lifecycle
- Critical write endpoints (sales invoice posting, returns, payment recording/allocation, stock transfers, status changes) require a client-generated `Idempotency-Key` UUID header (plus request timestamp).
- Inside the **exact same ACID database transaction** as the business mutation, the backend inserts into `idempotency_keys` scoped by `(user_id, endpoint, idempotency_key)` with `status = 'IN_PROGRESS'` and `request_hash`:
  - **New key:** Execute the business transaction, update the `idempotency_keys` row to `status = 'COMPLETED'` with `response_code` and `response_body`, and commit atomically.
  - **In-flight duplicate request:** A concurrent retry arriving before Transaction 1 finishes blocks briefly on the unique index lock (with a short `lock_timeout`) and returns `409 Conflict` (`Idempotency-In-Progress`) if Transaction 1 is still active, or proceeds to replay once Transaction 1 commits.
  - **Identical retry (`COMPLETED` + matching `request_hash`):** Return the stored `response_code` and `response_body` without re-executing stock, sequence, or ledger writes.
  - **Conflicting payload (`COMPLETED` + different `request_hash`):** Reject with `409 Conflict` / `422 Unprocessable Entity`.
  - **Failed transactions & server errors (`4xx` / `5xx`):** Any rolled-back business error rolls back the `idempotency_keys` insert atomically—never leaving a phantom `COMPLETED` record—so the client can safely retry after fixing input or recovering from a transient error.
  - **Key expiration & unsafe duplicate prevention:** Replay records carry an operational `expires_at` window (e.g., 7–30 days), and requests bearing stale timestamps older than that window are rejected so an expired key can **never** be replayed to create an unsafe duplicate financial transaction.

### 5.2 Concurrency-Safe Financial-Year Invoice Sequences
- `document_sequences` is standardized on `(business_id, financial_year_id, document_type, location_id)` (with `location_id` nullable when business-wide numbering is used, or non-null if per-location numbering is confirmed in `Q8`), holding `prefix` and `current_number`.
- During document posting (never on draft creation), the service acquires `SELECT ... FOR UPDATE` on the matching `document_sequences` row, increments `current_number`, formats `document_number`, and writes the posted document within the same transaction.
- A database unique constraint on `(business_id, financial_year_id, document_type, document_number)` (`WHERE document_number IS NOT NULL`) guarantees posted document uniqueness even under configuration changes.

### 5.3 Reversal Consistency & Lineage
- Posted invoices, returns, payments, allocations, and movements cannot be deleted.
- Reversing a posted financial document requires acquiring `SELECT ... FOR UPDATE` on the original document, verifying `status = 'POSTED'`, transitioning the original to `status = 'REVERSED'`, and creating a counter-document/entry referencing `reversal_of_document_id` (plus `reversal_of_movement_id` on `stock_movements`, `reversal_of_entry_id` on `party_ledger_entries`, and `reversal_of_allocation_id` on `payment_allocations`).
- Return documents keep `original_invoice_id` distinct from `reversal_of_document_id` so partial/full returns against an invoice remain clearly separated from reversing a posted document itself.
- Partial unique constraints on reversal foreign keys prevent any posted document, movement, allocation, or ledger entry from being reversed twice.

---

## 6. Party Ledgers, Payment Allocations & General Ledger Reconciliation

- **Single Source of Truth:**
  - Invoices (`sales_invoices`, `purchase_invoices`), Returns (`sales_returns`, `purchase_returns`), `opening_balances`, and `payments` are the canonical financial documents.
  - `payment_allocations` tracks every rupee settled against a specific target document (`SALES_INVOICE`, `PURCHASE_INVOICE`, `OPENING_BALANCE`) with `status` (`ACTIVE`, `REVERSED`).
  - `party_ledger_entries` is an append-only subledger written atomically when any financial document, opening balance, or reversal posts.
- **Payment Allocation Integrity:**
  - Every allocation or unallocation locks **both** the `payments` row and all target document rows via `SELECT ... FOR UPDATE` in deterministic order inside one transaction.
  - Under those locks, the service validates aggregate active allocations against both `payment.amount` (`payment.unallocated_amount >= 0`) and each target's remaining `balance_due` (`balance_due >= 0`), and enforces party/direction matching.
  - Remaining `payment.unallocated_amount > 0` represents an explicit unallocated advance balance available for future allocation or refund/reversal.
  - Reversing a payment marks active `payment_allocations` as `REVERSED` (with counter-entry lineage), restores `target.balance_due` / `paid_amount` and `payment.unallocated_amount` atomically, and posts counter `party_ledger_entries`.
- **Reconciliation Guarantee:**
  - At any point in time, `SUM(unpaid target balance_due) - SUM(unallocated credits/advances)` equals the party's net subledger balance.
  - In Phase 3, `party_ledger_entries` will reconcile 1:1 against the Accounts Receivable / Accounts Payable control accounts in the double-entry General Ledger.

---

## 7. Frontend Architecture & Print Outputs

- **Responsive SPA (`React` + `JavaScript` + `Vite`):**
  - Feature-sliced directory layout (`src/features/sales`, `inventory`, `parties`, `payments`, `reports`, etc.) with shared UI primitives and API client (`axios` or `fetch` wrapper with automatic `Idempotency-Key` generation on mutations).
  - Mobile-first billing and stock lookup views alongside keyboard-efficient desktop counter billing.
- **Invoice Printing:**
  - Backend generates authoritative **A4 / A5 GST-ready PDF invoices** (via WeasyPrint/ReportLab or equivalent HTML-to-PDF) and structured **80mm thermal receipt** payloads/PDFs so totals and tax lines always match server records.

---

## 8. Accounting & GST Architecture (Design-Gated)

All accounting and GST engine components remain **unimplemented** until a formal Accounting & GST Specification is reviewed by the CA and approved. The architecture prepares cleanly for:
- Effective-dated tax rate tables (`effective_from`, `effective_to`), HSN/SAC attributes, and state-code place-of-supply evaluation (`CGST + SGST` vs. `IGST`).
- Inclusive vs. exclusive tax extraction and configurable invoice rounding (`round_off`).
- Linked credit/debit notes for GST return reporting and ITC eligibility tracking.

---

## 9. Environment Infrastructure & Cloud Provider Portability

- **Explicit Three-Environment Separation:** Maintain independent configurations, environment variables, and credentials for `development`, `staging`, and `production`:
  - **`development`:** Windows Docker Desktop + Docker Compose for local PostgreSQL 15+ and repeatable dev services (never using production data; Docker must **not** become a production database dependency).
  - **`staging`:** Dedicated Supabase project (separate database, credentials, and configuration) established at Sub-Milestone `0.7` for backup/restore drills, migration validation, acceptance testing, and release verification using synthetic/anonymized data only.
  - **`production`:** Separate Supabase project provisioned only when preparing for live release, never sharing staging credentials or DB access, restricted to authorized administrators.
- **Database:** Standard SQLAlchemy 2.x + Alembic version-controlled migrations targeting vanilla PostgreSQL 15+ features (avoiding proprietary Supabase-only SQL extensions or PostgREST coupling in core app logic; React never holds DB or Supabase service-role credentials).
- **Backend:** Stateless Docker container configured exclusively via 12-factor environment variables (`DATABASE_URL`, `STORAGE_*`, `AUTH_*`).
- **Storage:** S3-compatible interface (`boto3` / standard S3 API) portable across Supabase Storage, Cloudflare R2, AWS S3, or Backblaze B2.
- **Frontend:** Static Vite build deployable to Vercel, Cloudflare Pages, Netlify, or any CDN.
