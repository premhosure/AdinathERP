# ERP Requirements — Adinath Agri Services

## 1. Business Overview & Objectives

**Adinath Agri Services** is an agricultural retail business dealing in products such as seeds, fertilizers, pesticides, micronutrients, and agri-inputs/equipment that require batch traceability, expiry monitoring, flexible unit conversions, credit management, and accurate financial/tax records.

### Primary Objectives
1. Replace manual or fragmented billing/stock tracking with an auditable, cloud-hosted ERP accessible from desktop, tablet, and mobile browsers.
2. Centralize all operations on a single PostgreSQL database with atomic transaction guarantees.
3. Enforce accurate stock, pricing, tax, customer/supplier credit, and payment allocation rules on the backend.
4. Support controlled, read-only collaboration with the business's Chartered Accountant (CA).

---

## 2. Complete Module Catalog (24 Modules)

1. Dashboard
2. Product management
3. Categories and brands
4. Inventory and stock movements
5. Batch and expiry management
6. Unit management and unit conversion
7. Sales and billing
8. Sales returns
9. Customers and customer ledger
10. Customer credit and outstanding
11. Suppliers and supplier ledger
12. Purchases and purchase returns
13. Payments and payment allocation
14. Expenses
15. Reports and analytics
16. Accounting and chart of accounts
17. GST reports and ITC management
18. Bank management and reconciliation
19. CA access and document sharing
20. User roles, permissions and audit logs
21. Notifications
22. Backup and restoration
23. Business settings
24. Financial year management

---

## 3. Confirmed Business Policy Defaults

The following baseline policies are **confirmed** for architectural and schema design:

| Area | Confirmed Default Policy |
| :--- | :--- |
| **Locations** | Start with **1 active shop/godown**; schema must support **multiple locations** (`locations` entity for shops, warehouses, godowns), location-specific inventory, and inter-location stock transfers from Day 1. |
| **Negative Stock** | **Blocked by default.** Outbound stock movements cannot reduce `batch_balances` below zero. |
| **Batch & Expiry Tracking** | **Configurable per product/category** (e.g., mandatory for seeds/pesticides, optional for non-perishable tools). |
| **Expired Stock** | **Blocked from normal sales.** System prevents billing expired batches in standard retail flows. |
| **Near-Expiry Alerts** | Configurable near-expiry alert thresholds at **90, 60, and 30 days** prior to expiry. |
| **Damaged / Returned Stock** | Support **non-sellable / quarantine stock status** (e.g., `QUARANTINE`, `DAMAGED`, `EXPIRED`) separate from `SELLABLE` stock so returned or damaged goods do not silently enter sellable inventory. |
| **Units & Pricing** | Support base units and multiple selling/purchase units (`bag`, `kg`, `L`, `mL`, `packet`, `piece`) with conversion factors and **configurable per-unit selling prices**. |
| **Tax & Pricing Modes** | Support **both GST-inclusive and GST-exclusive** pricing, and **both intra-state (CGST + SGST) and inter-state (IGST)** tax treatment (actual calculation implementation gated on formal GST spec). |
| **Discounts** | Employee discounts enforced server-side against **role/permission limits**. |
| **Credit Control** | Support **customer credit warnings and manager-authorized overrides** (with mandatory audit capture). |
| **Returns & Legacy Adjustments** | Support **invoice-linked returns** (credit/debit notes, refunds, and outstanding adjustments) as well as **controlled legacy adjustments** (permission-gated, audited). |
| **Invoice Print Formats** | Support **A4/A5 invoice PDFs** and **80mm thermal receipts**. |
| **Cash Register** | Include **daily cash-register reconciliation** (opening float, cash inflows/outflows, deposits, variance tracking). |
| **CA Access** | Restricted and **read-only by default**, supporting both **portal access** and **authorized downloadable compliance reports**. |

---

## 4. Functional Requirements by Domain

### 4.1 Platform, Locations & Governance
- Store business profile, GSTIN/state metadata (when configured), and operational preferences.
- Manage financial years (active FY, lock/close rules, and per-FY sequential document numbering).
- Manage `locations` (code, name, type: `SHOP` / `WAREHOUSE` / `GODOWN`, active status).
- Enforce Role-Based Access Control (RBAC) across all endpoints and record immutable `audit_logs` for sensitive mutations, overrides, reversals, and configuration changes.

### 4.2 Catalog, Units & Multi-Location Inventory
- Organize products by category and brand, with SKU/barcode, HSN/SAC placeholder, batch-tracking flag, expiry-tracking flag, and reorder threshold.
- Define base unit and unit conversion mappings per product or standard unit pair, plus configurable unit pricing (purchase rate, selling price, MRP).
- Record every stock change exclusively via append-only `stock_movements` (opening stock, purchase receipt, purchase return, sale, sales return, inter-location transfer out/in, stock adjustment, quarantine/write-off).
- Maintain `batch_balances` per `(location_id, product_id, batch_id, stock_status)` transactionally with `stock_movements`.

### 4.3 Sales, Purchases, Returns & Payments
- **Purchases & Purchase Returns:** Record supplier bills, batch/expiry details, landing costs, supplier debit notes/returns, and inward/outward stock movements.
- **Sales & Billing:** Support fast counter billing (desktop/tablet/mobile), barcode/product search, batch selection, unit selection, discount limits, credit warnings/overrides, idempotent submission, and A4/A5 PDF or 80mm thermal print outputs.
- **Sales Returns:** Support partial/full invoice-linked returns, selection of restock status (`SELLABLE` vs. `QUARANTINE`/`DAMAGED`), credit note issuance, refund payout, or outstanding adjustment.
- **Payments & Allocations:** Support Cash, UPI, Bank Transfer, Credit (unpaid/partial), and mixed/split payments. Allocate payments explicitly to specific invoices or record unallocated on-account advances.
- **Daily Cash Register:** Track daily shift/register opening cash, cash sales, cash refunds, cash expenses, bank deposits, and closing count reconciliation.

### 4.4 Accounting, Banking, GST & Reporting (Design-Gated)
- Track operational expenses and bank accounts with statement reconciliation.
- Implement double-entry Chart of Accounts, general ledger journals, and subledger reconciliation **only after** a documented Accounting Specification is approved.
- Implement effective-dated GST rate lookup, place-of-supply logic, CGST/SGST/IGST split, rounding rules, GSTR-1/GSTR-3B summaries, and ITC management **only after** a documented GST Specification is reviewed with the CA and approved.

---

## 5. Non-Functional Requirements

- **Responsiveness:** Full operational usability across desktop monitors, tablets, and mobile phones.
- **Data Integrity:** Zero floating-point arithmetic for quantities or currency (`NUMERIC` fixed-point decimals only); ACID transactions with row-level locks on concurrent stock, sequence, and balance mutations.
- **Idempotency & Auditability:** Safe retry semantics for billing and payment endpoints; non-destructive reversals with full lineage.
- **Security & Isolation:** Strict separation of Development, Staging, and Production environments; zero DB secrets in browser code; automated + independent off-site backups with verified restore drills.
- **Portability:** Zero hard vendor lock-in in application domain logic.

---

## 6. Pending Confirmations & Unresolved Business Questions

> **Important:** Suggested defaults below are marked **`PROPOSED`**, **not `FINAL`**. Unresolved shop-specific tax, accounting, and operational rules remain **`PENDING CONFIRMATION`** and must not be coded or hardcoded until explicitly confirmed before their respective module phase.

| ID | Topic | Unresolved Question | Status & Proposed Default (`PROPOSED`, Not Final) | Target Phase |
| :--- | :--- | :--- | :--- | :--- |
| **Q1** | **GST Registration Type** | Is Adinath Agri Services registered as a Regular GST taxpayer, Composition dealer, or exempt/unregistered? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Do not assume—require explicit confirmation and CA review before Phase 3 GST design. | Phase 2/3 |
| **Q2** | **Detailed Tax & Accounting Treatment** | What are the exact HSN/tax slab mappings (0%, 5%, 12%, 18%), mixed-tax invoice rules, ITC eligibility rules (e.g., exempt vs. taxable inputs), and CoA account structure? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Defer all tax calculation logic and journal posting schemas to a formal Accounting & GST Specification reviewed with the CA. | Phase 3 |
| **Q3** | **Invoice Rounding Rules** | Should invoice grand totals auto-round to the nearest rupee (`round_off` adjustment) or retain exact paise? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Configurable per business setting, defaulting to nearest-rupee rounding (`ROUND_HALF_UP`) once confirmed with CA. | Phase 2/3 |
| **Q4** | **Expired Stock Clearance** | Should expired batches be strictly restricted to write-off / supplier-return vouchers only, or also allow a manager-authorized clearance flow? | **Status:** `CONFIRMED`<br>**Confirmed Rule:** Allow exit from inventory *only* via `EXPIRED` write-off or supplier-return vouchers (never via sales billing). | Phase 1/2 |
| **Q5** | **Near-Expiry Alert Channels** | Should 90/60/30-day expiry alerts appear only in-app (Dashboard/Notifications) or also via email/WhatsApp digest? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** In-app notification center + dashboard widget first; external email/messaging channels optional in Phase 4. | Phase 4 |
| **Q6** | **Employee Discount Thresholds** | What exact percentage/amount discount limits apply to cashiers vs. managers, and are discounts always pre-tax? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Configurable role-based max discount % (e.g., 5% cashier, 15% manager, unlimited owner), applied pre-tax per standard GST practice (subject to CA confirmation). | Phase 2 |
| **Q7** | **Credit Limit Override Rules** | When a customer exceeds their credit limit or overdue days limit, what specific roles can authorize the override, and is an override reason + PIN/re-auth required? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Soft warning below 100%, hard warning at/above 100% requiring Manager/Owner role authorization + mandatory reason logged to `audit_logs`. | Phase 2 |
| **Q8** | **Invoice Numbering Format** | What prefix/series format is desired (e.g., `AAS/26-27/0001`), and should Tax Invoices, Bills of Supply, Credit Notes, and Debit Notes use separate sequences or per-location prefixes? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Separate concurrency-safe sequences keyed by `(business_id, financial_year_id, document_type, location_id)` (with `location_id` nullable for business-wide numbering, or non-null if per-location numbering is confirmed). | Phase 0/2 |
| **Q9** | **Opening Balances & Cutover** | Will go-live occur at FY start (April 1) or mid-year? Will customer/supplier opening balances be imported as lump sums or invoice-by-invoice open bills? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Support invoice-wise open bills for accurate aging/allocation plus a single-entry opening-balance option for legacy lump sums. | Phase 0/2 |
| **Q10** | **Minimum Selling Price / Cost Floor** | When configuring multi-unit prices, should the system warn or block if selling price falls below batch purchase cost? | **Status:** `CONFIRMED`<br>**Confirmed Rule:** **Hard block** — never allow configuring or selling below batch purchase cost / unit cost floor. | Phase 1/2 |
| **Q11** | **CA Access Scope & Validity** | Should CA access grants be time-bound/per-FY, and which specific document types (e.g., supplier bill attachments, GSTR exports, trial balance) should be shared by default? | **Status:** `PENDING CONFIRMATION`<br>**PROPOSED:** Financial-year-scoped read-only portal role with downloadable GSTR, ledger, register, and voucher export bundles. | Phase 4 |
