# Database Design (Conceptual) — Adinath Agri Services ERP

> **Stage Notice:** This is a conceptual database architecture specification. **No tables have been created yet.** Every table, index, and constraint will be introduced incrementally via versioned **Alembic migrations** during its corresponding development phase.

---

## 1. Global Schema Standards

- **Target Engine:** PostgreSQL 15+ accessed exclusively through the FastAPI backend via SQLAlchemy 2.x and version-controlled Alembic migrations (portable to standard PostgreSQL hosting; never accessed directly by the React frontend).
- **Environment Database Targets:**
  - `development`: Local Windows Docker Desktop + Docker Compose PostgreSQL 15+ (never production data; Docker is never a production database dependency).
  - `staging`: Dedicated Supabase project (separate DB, credentials, and config) established at Sub-Milestone `0.7` for migration validation, acceptance testing, release verification, and restore drills (synthetic/anonymized data only).
  - `production`: Separate Supabase project provisioned only when preparing for live release, never sharing staging credentials or DB access.
- **Primary Keys:** UUIDv7 / UUIDv4 (`UUID`) or `BIGINT GENERATED ALWAYS AS IDENTITY` (to be standardized in Phase 0 initial migration).
- **Monetary Precision:** `NUMERIC(14, 2)` for all amounts, prices, taxes, discounts, and balances. **Never use `FLOAT` or `DOUBLE PRECISION`.**
- **Quantity & Conversion Precision:** `NUMERIC(14, 4)` for stock quantities, unit conversion multipliers, and weights/volumes.
- **Timestamps:** `TIMESTAMPTZ` stored in UTC (`created_at`, `updated_at`, `posted_at`).
- **Immutability:** Financial, stock movement, ledger, and audit tables are append-only; rows are never physically deleted. Corrections use status state machines and explicit reversal entries.

---

## 2. Explicit Database Integrity Requirements

The database schema itself—not just application code—must enforce core financial and stock invariants:

### 2.1 Inventory Consistency, Status Transitions & Concurrent Initial-Row Handling
- **`stock_movements` (Immutable History):** Every physical stock change inserts a signed base-unit quantity (`base_quantity_delta != 0`) tagged with `(location_id, product_id, batch_id, stock_status)`.
- **`batch_balances` (Transactional Projection):** Holds `quantity_on_hand NUMERIC(14, 4) NOT NULL CHECK (quantity_on_hand >= 0)` keyed by a unique constraint over `(location_id, product_id, batch_id, stock_status)` using PostgreSQL 15+ `UNIQUE NULLS NOT DISTINCT` so non-batched products (`batch_id IS NULL`) are locked identically to batched products.
- **Quantity-Preserving Status Transitions:** Changing stock status (`SELLABLE` ↔ `QUARANTINE`, `QUARANTINE`/`SELLABLE` → `DAMAGED` or `EXPIRED`) executes inside one ACID transaction: lock both `from_status` and `to_status` balance rows in deterministic order, insert paired `STATUS_TRANSFER_OUT` (`-Q`) and `STATUS_TRANSFER_IN` (`+Q`) rows in `stock_movements` sharing a non-null `paired_movement_group_id`, and update both `batch_balances` rows so total physical stock across all statuses remains invariant ($\sum \Delta = 0$).
- **Concurrency when the initial balance row does not yet exist:**
  1. Execute `INSERT INTO batch_balances (location_id, product_id, batch_id, stock_status, quantity_on_hand) VALUES (..., 0) ON CONFLICT DO NOTHING;`
  2. Immediately execute `SELECT id, quantity_on_hand FROM batch_balances WHERE ... FOR UPDATE;` inside the same ACID transaction.
  3. Validate `quantity_on_hand + base_quantity_delta >= 0`, insert into `stock_movements`, and update `batch_balances.quantity_on_hand`.
- **Inventory Reconciliation Invariants:**
  - Per-status balance invariant for every `(location_id, product_id, batch_id, stock_status)`:
    $$\text{batch\_balances.quantity\_on\_hand} = \sum \text{stock\_movements.base\_quantity\_delta}$$
  - Status-transfer invariant: every `paired_movement_group_id` sums to `0` across all statuses, proving status transitions never create or destroy physical stock.

### 2.2 Duplicate Transaction Prevention & Invoice Sequencing
- **`idempotency_keys`:** Unique index on `(user_id, endpoint, idempotency_key)` with `status` (`IN_PROGRESS`, `COMPLETED`), `request_hash`, `response_code`, `response_body`, and `expires_at` (`TIMESTAMPTZ`). Updated to `COMPLETED` in the **same ACID transaction** as the business mutation; failed/rolled-back transactions roll back the key insert so transient errors do not lock out retries. Stale requests past the retention window are rejected so expired keys cannot trigger unsafe duplicate financial transactions.
- **Concurrency-Safe Invoice Numbering:** `document_sequences` is keyed by `UNIQUE NULLS NOT DISTINCT (business_id, financial_year_id, document_type, location_id)` (where `location_id` is nullable for business-wide numbering or non-null if per-location numbering is confirmed), locked via `SELECT ... FOR UPDATE` on posting, and backed by `UNIQUE (business_id, financial_year_id, document_type, document_number) WHERE document_number IS NOT NULL` on posted document tables.

### 2.3 Payment Allocation Integrity
- `payments` tracks `amount NUMERIC(14, 2) CHECK (amount > 0)` and `unallocated_amount NUMERIC(14, 2) CHECK (unallocated_amount >= 0 AND unallocated_amount <= amount)`. Any remaining `unallocated_amount > 0` is explicitly preserved as an unallocated customer/supplier advance balance.
- Target documents (`sales_invoices`, `purchase_invoices`, `opening_balances`) track `total_amount >= 0`, `paid_amount >= 0`, and `balance_due >= 0` with `CHECK (paid_amount + balance_due = total_amount)` (accounting for settled allocations and linked return adjustments).
- `payment_allocations` includes `status` (`ACTIVE`, `REVERSED`), `allocated_amount NUMERIC(14, 2) CHECK (allocated_amount > 0)`, and `reversal_of_allocation_id`.
- **Allocation Uniqueness & Locking:** A partial unique index `UNIQUE (payment_id, target_type, target_id) WHERE status = 'ACTIVE'` prevents duplicate active allocations to the same document. Every allocation or reversal acquires `SELECT ... FOR UPDATE` on **both** the `payments` row and all target document rows in deterministic order, validating under lock that `SUM(ACTIVE allocations for payment) <= payment.amount` and `SUM(ACTIVE allocations for target) <= target.total_amount`, then updating `unallocated_amount`, `paid_amount`, and `balance_due` atomically.
- **Reversal of Allocations / Payments:** Reversing a payment marks its `ACTIVE` allocations as `REVERSED` (or writes linked counter-records via `reversal_of_allocation_id`), restores `target.balance_due`, `target.paid_amount`, and `payment.unallocated_amount` under row locks, and posts counter `party_ledger_entries`. Reversing an invoice with `ACTIVE` allocations is blocked until allocations are unlinked/reversed first.

### 2.4 Standardized Transaction Reversal References & Duplicate Guard
All tables use consistent reversal foreign-key naming (distinct from `original_invoice_id` on sales/purchase returns):
- **Financial Documents** (`sales_invoices`, `purchase_invoices`, `sales_returns`, `purchase_returns`, `payments`):
  - `reversal_of_document_id` → self-referencing `id` (`NULL` for normal documents; non-null on reversal counter-documents)
  - `reversal_reason` (`TEXT`, `CHECK (reversal_of_document_id IS NULL OR length(trim(reversal_reason)) > 0)`)
  - **Duplicate reversal prevention:** Original document transitions `POSTED` → `REVERSED` under `SELECT ... FOR UPDATE`, **and** a partial unique index `UNIQUE (reversal_of_document_id) WHERE reversal_of_document_id IS NOT NULL AND status = 'POSTED'` guarantees at most one posted reversal per original document.
- **Append-Only Ledger & Movement Tables:**
  - `stock_movements`: `reversal_of_movement_id` → `stock_movements.id`, with `UNIQUE (reversal_of_movement_id) WHERE reversal_of_movement_id IS NOT NULL`.
  - `party_ledger_entries`: `reversal_of_entry_id` → `party_ledger_entries.id`, with `UNIQUE (reversal_of_entry_id) WHERE reversal_of_entry_id IS NOT NULL`.
  - `payment_allocations`: `reversal_of_allocation_id` → `payment_allocations.id`, with `UNIQUE (reversal_of_allocation_id) WHERE reversal_of_allocation_id IS NOT NULL`.
- **Return Lineage:** `sales_returns.original_invoice_id` → `sales_invoices.id` (nullable only for permission-gated `LEGACY_ADJUSTMENT` returns) and `purchase_returns.original_invoice_id` → `purchase_invoices.id`.

---

## 3. Conceptual Entity Groups by Phase

### Phase 0: Governance, Locations & Security
- `businesses`: Legal name, trade name, state code, GSTIN (nullable until confirmed), base currency (`INR`), settings JSON.
- `locations`: `id`, `business_id`, `code`, `name`, `location_type` (`SHOP`, `WAREHOUSE`, `GODOWN`), `is_default`, `is_active`, `address`.
- `financial_years`: `id`, `business_id`, `code` (e.g., `2026-27`), `start_date`, `end_date`, `is_active`, `is_closed`.
- `document_sequences`: `id`, `business_id`, `financial_year_id`, `location_id` (nullable), `document_type`, `prefix`, `current_number` (`UNIQUE NULLS NOT DISTINCT (business_id, financial_year_id, document_type, location_id)`).
- `users`, `roles`, `permissions`, `role_permissions`, `user_roles` (with optional `max_discount_pct`, `location_scope`, and CA read-only/FY scope attributes).
- `idempotency_keys`: `id`, `user_id`, `endpoint`, `idempotency_key`, `request_hash`, `status`, `response_code`, `response_body`, `expires_at`.
- `audit_logs`: `id`, `actor_user_id`, `action`, `entity_type`, `entity_id`, `reason`, `before_state`, `after_state`, `ip_address`, `user_agent`, `created_at` (PostgreSQL `UPDATE`/`DELETE`/`TRUNCATE` privileges revoked from the application DB role; secrets redacted before insert).

### Phase 1: Catalog, Units & Multi-Location Batch Inventory
- `categories`, `brands`: Product classification; `categories` can carry default `requires_batch` / `requires_expiry` flags.
- `units`: `id`, `code` (`BAG`, `KG`, `L`, `ML`, `PKT`, `PCS`), `name`, `is_fractional_allowed`.
- `unit_conversions`: Product-specific or standard mappings (`product_id`, `from_unit_id`, `to_base_unit_id`, `conversion_factor NUMERIC(14, 4) CHECK (conversion_factor > 0)`).
- `products`: `id`, `sku`, `barcode`, `name`, `category_id`, `brand_id`, `base_unit_id`, `hsn_sac_code`, `track_batches`, `track_expiry`, `near_expiry_alert_days` (supporting 90/60/30-day thresholds), `min_stock_alert_qty`, `is_active`.
- `product_unit_prices`: Configurable pricing per selling unit (`product_id`, `unit_id`, `mrp`, `default_selling_price`, `tax_inclusive_flag`, `is_active`).
- `product_batches`: `id`, `product_id`, `batch_number`, `mfg_date`, `expiry_date`, `purchase_cost_per_base_unit`, `mrp`, `is_blocked`.
- `stock_movements`: `id`, `location_id`, `product_id`, `batch_id` (nullable), `stock_status` (`SELLABLE`, `QUARANTINE`, `DAMAGED`, `EXPIRED`), `movement_type`, `entered_unit_id`, `entered_quantity`, `base_quantity_delta`, `paired_movement_group_id` (nullable; required on status transfers), `reference_type`, `reference_id`, `reversal_of_movement_id`, `created_by`, `created_at`.
- `batch_balances`: `id`, `location_id`, `product_id`, `batch_id` (nullable), `stock_status`, `quantity_on_hand CHECK (quantity_on_hand >= 0)`, `updated_at`.
- `stock_transfers` & `stock_transfer_items`: `from_location_id`, `to_location_id`, `status` (`DRAFT`, `DISPATCHED`, `RECEIVED`, `CANCELLED`), linking paired `TRANSFER_OUT` and `TRANSFER_IN` movements.

### Phase 2: Parties, Trade, Ledgers & Cash Register
- `customers` & `suppliers`: Contact info, GSTIN (optional), state code, `credit_limit`, `credit_days`, `is_active`.
- `opening_balances`: `party_type` (`CUSTOMER` / `SUPPLIER`), `party_id`, `financial_year_id`, `reference_no`, `bill_date`, `direction` (`DEBIT`/`CREDIT`), `amount`, `balance_due`, `is_legacy_bill`.
- `purchase_invoices` & `purchase_invoice_items`: `location_id`, `supplier_id`, `financial_year_id`, `document_number`, supplier bill ref, status (`DRAFT`, `POSTED`, `REVERSED`), `reversal_of_document_id`, `reversal_reason`, totals, `paid_amount`, `balance_due`.
- `purchase_returns` & `purchase_return_items`: `document_number`, `original_invoice_id` (nullable only for legacy adjustment), `reversal_of_document_id`, `reversal_reason`, reason, status, total.
- `sales_invoices` & `sales_invoice_items`: `location_id`, `customer_id`, `financial_year_id`, `document_number` (unique per business/FY/document_type when posted), `status` (`DRAFT`, `POSTED`, `REVERSED`), `reversal_of_document_id`, `reversal_reason`, `pricing_mode` (`TAX_INCLUSIVE` / `TAX_EXCLUSIVE`), discount fields, `credit_override_by`, `credit_override_reason`, `total_amount`, `paid_amount`, `balance_due`, `print_format_last_used`.
- `sales_returns` & `sales_return_items`: `document_number`, `original_invoice_id` (nullable only for permission-gated legacy adjustment), `reversal_of_document_id`, `reversal_reason`, `return_mode` (`CREDIT_NOTE`, `REFUND`, `OUTSTANDING_ADJUSTMENT`), `restock_status` (`SELLABLE`, `QUARANTINE`, `DAMAGED`), total.
- `payments` & `payment_allocations`:
  - `payments`: `party_type`, `party_id`, `direction` (`RECEIPT` / `PAYOUT`), `payment_mode` (`CASH`, `UPI`, `BANK`, `CHEQUE`), `amount`, `unallocated_amount`, `reference_no`, `status` (`POSTED`, `REVERSED`), `reversal_of_document_id`, `reversal_reason`.
  - `payment_allocations`: `payment_id`, `target_type` (`SALES_INVOICE`, `PURCHASE_INVOICE`, `OPENING_BALANCE`), `target_id`, `allocated_amount`, `status` (`ACTIVE`, `REVERSED`), `reversal_of_allocation_id`.
- `party_ledger_entries`: Append-only subledger (`party_type`, `party_id`, `financial_year_id`, `entry_date`, `source_type`, `source_id`, `debit_amount`, `credit_amount`, `reversal_of_entry_id`) ensuring single-source-of-truth balance history and future GL control-account reconciliation.
- `cash_register_sessions` & `cash_register_entries`: `location_id`, `opened_by`, `closed_by`, `opening_float`, `expected_closing_cash`, `actual_counted_cash`, `variance_amount`, `status` (`OPEN`, `CLOSED`), linking cash sales, cash refunds, cash expenses, and bank/safe drops.

### Phase 3: Accounting, Banking & GST *(Design-Gated — Do Not Migrate Without Approved Spec & CA Review)*
- `tax_rates` (effective-dated: `hsn_sac_code`, `cgst_rate`, `sgst_rate`, `igst_rate`, `cess_rate`, `effective_from`, `effective_to`).
- `expenses` & `expense_categories`.
- `bank_accounts` & `bank_transactions` (statement import/reconciliation status).
- `chart_of_accounts`, `journal_entries`, `journal_lines` (double-entry balanced constraint `SUM(debit) = SUM(credit)` per journal, with `party_type`/`party_id` tagging for AR/AP subledger reconciliation).

### Phase 4: Reporting, CA Sharing & Notifications
- `ca_access_grants`: `user_id`, `financial_year_id`, `expires_at`, `allowed_report_scopes`, `is_active`.
- `shared_documents` / `compliance_exports`: Signed object-storage metadata, checksum, generated timestamp, download audit.
- `notifications`: `notification_type` (`EXPIRY_90`, `EXPIRY_60`, `EXPIRY_30`, `LOW_STOCK`, `CREDIT_OVERDUE`, `BACKUP_STATUS`), `location_id`, `entity_type`, `entity_id`, `is_read`, `created_at`.

---

## 4. Alembic Migration Rules & Production Safety

1. One logical schema change per migration with meaningful revision messages.
2. Every migration must define both `upgrade()` and `downgrade()` so reversibility can be verified in **disposable test databases**.
3. **Never execute destructive Alembic downgrades against Production** where dropping tables or columns could destroy business data. Production schema recovery must use a reviewed **forward-fix migration** or **backup restoration** from the pre-migration snapshot.
4. Never edit an already-applied migration in Staging or Production; issue a new corrective migration instead.
5. Test every migration against local Docker PostgreSQL (`pytest` round-trip) and the dedicated Staging Supabase project before applying to Production (with a pre-migration Production snapshot prior to Prod rollout).
