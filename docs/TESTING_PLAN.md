# Testing Plan — Adinath Agri Services ERP

## 1. Testing Strategy

Because this ERP handles real inventory and financial transactions, critical logic must be verified against **real PostgreSQL behavior** (row locks, unique constraints, `CHECK` constraints, `NUMERIC` precision)—never mocked databases alone.

### Test Pyramid
1. **Unit Tests (`pytest` — Fast, Isolated):**
   - Decimal rounding, unit conversion calculations, discount cap validation, permission matrix checks, near-expiry bucket classification (90 / 60 / 30 days).
2. **PostgreSQL Integration Tests (`pytest` — Authoritative):**
   - Run against **local Docker Compose PostgreSQL 15+** (Docker Desktop on Windows for `development`, or ephemeral CI PostgreSQL) with real Alembic migrations applied (`alembic upgrade head`). Never use production data in local development or tests.
   - Verify transaction rollbacks, `SELECT ... FOR UPDATE` locking, unique constraints, and foreign-key lineage.
3. **Concurrency & Transaction Tests (`pytest`):**
   - Multi-threaded / `asyncio.gather` parallel requests hitting real local PostgreSQL connections to prove zero overselling, zero duplicate invoice numbers, and safe initial-row creation.
4. **Staging Verification & Frontend / E2E Smoke Tests:**
   - Component tests for billing/payment forms and responsive layout checks; E2E smoke tests for critical flows (Purchase → Sale → Return → Payment → Cash Close).
   - Dedicated **Staging Supabase** validation (established at Sub-Milestone `0.7`) for migration validation, acceptance testing, release verification, and backup restore drills using synthetic or anonymized data only.

---

## 2. Critical Business Logic Test Matrix

| Domain | Required Test Scenarios |
| :--- | :--- |
| **Inventory & Concurrency** | • Concurrent inbound receipts for a **brand-new `(location_id, product_id, batch_id, stock_status)`** where no `batch_balances` row exists yet (verifies atomic upsert + `FOR UPDATE`).<br>• Two simultaneous sales racing for the last 5 bags of stock: one succeeds, the second fails cleanly with insufficient stock (zero negative `batch_balances`).<br>• Multi-line deadlock prevention under opposite item ordering.<br>• **Reconciliation assertion:** `batch_balances.quantity_on_hand == SUM(stock_movements.quantity_delta)` after every test suite. |
| **Batch, Expiry & Stock Status** | • Billing an expired batch fails in normal sales.<br>• Near-expiry query accurately flags batches at **90, 60, and 30 days**.<br>• Damaged/returned items routed to `QUARANTINE` or `DAMAGED` are excluded from `SELLABLE` billing stock.<br>• Status transitions (`SELLABLE` ↔ `QUARANTINE`/`DAMAGED`/`EXPIRED`) write paired movements summing to zero across statuses so total physical stock is preserved.<br>• Multi-location transfer atomically deducts source location and credits destination location. |
| **Transaction Safety & Idempotency** | • Atomic commit/rollback of `idempotency_keys` alongside the business mutation (failed `4xx`/`5xx` requests leave no phantom `COMPLETED` record).<br>• Concurrent in-flight duplicate request is blocked/rejected (`409 Conflict`) rather than double-executed.<br>• Replaying the same `Idempotency-Key` with identical payload returns cached response without duplicate stock, sequence, or ledger writes.<br>• Reusing an `Idempotency-Key` with a modified payload is rejected (`409`/`422`), and stale/expired requests are rejected so expired keys cannot create duplicate financial transactions.<br>• Parallel billing requests generate strictly unique, gap-controlled FY/location invoice numbers. |
| **Payments, Ledgers & Returns** | • Concurrent allocations lock both payment and target documents; aggregate allocations exceeding `payment.unallocated_amount` or `target.balance_due` are rejected.<br>• Partial unique constraint blocks duplicate `ACTIVE` allocations while preserving `REVERSED` history; remaining `unallocated_amount` is tracked cleanly as an unallocated advance.<br>• Reversing a posted invoice/payment transitions original status `POSTED` → `REVERSED`, writes linked reversals (`reversal_of_document_id`, `reversal_of_movement_id`, `reversal_of_entry_id`, `reversal_of_allocation_id`), restores stock/balances, and blocks a second reversal.<br>• Invoice-linked returns (`original_invoice_id`) vs. permission-gated legacy adjustments both keep `party_ledger_entries` consistent. |
| **Credit, Discounts & Cash Register** | • Employee discount exceeding role cap is rejected by backend.<br>• Credit limit exceeded triggers warning; manager override succeeds and writes `audit_logs` with actor + reason.<br>• Daily cash-register session totals (`opening_float + cash_sales - cash_refunds - cash_expenses - bank_drops`) match expected closing cash and record variance. |
| **Security, Audit & CA Access** | • Application DB role can `INSERT`/`SELECT` `audit_logs` and is blocked by PostgreSQL permissions/triggers from `UPDATE`/`DELETE`/`TRUNCATE`.<br>• Audit payloads strip passwords, hashes, JWTs, refresh tokens, and credentials.<br>• CA user can read authorized reports and download compliance bundles for granted FYs, and receives `403 Forbidden` on any mutation or admin route.<br>• Unauthenticated or unauthorized role requests fail with `401`/`403`. |
| **Accounting & GST (Phase 3 Gate)** | • Deferred until formal Accounting & GST spec is approved.<br>• Must verify balanced journals (`SUM(debits) == SUM(credits)`), AR/AP control-account reconciliation with party subledgers, effective-dated tax rates, CGST+SGST vs. IGST, and inclusive/exclusive tax extraction. |

---

## 3. Migration & Backup Verification Tests

- **Migration Round-Trip Test (Disposable DBs Only):** In CI, execute `alembic upgrade head`, then `alembic downgrade base` (or previous revision), then `alembic upgrade head` again against a **disposable test database** (never Production) to verify clean reversibility.
- **Phased Restore Verification Tests:**
  - **Phase 0:** Execute Staging restore drill verifying backup creation, encryption, independent off-site retrieval, decryption, `pg_restore`, and `alembic current` on Phase 0 tables.
  - **Phases 1–3+:** Extend Staging restore verification to run full stock-movement, invoice/payment allocation, and party-ledger reconciliation assertions once those modules exist.
