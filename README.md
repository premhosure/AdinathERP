# Adinath Agri Services ERP

A production-oriented Enterprise Resource Planning (ERP) web application for **Adinath Agri Services**, built from scratch for real agricultural retail operations, accurate inventory tracking, and auditable financial workflows.

---

## Project Objective

- Provide a centralized, cloud-hosted ERP accessible from desktops, laptops, tablets, and mobile devices via any modern web browser.
- Maintain a single, authoritative cloud PostgreSQL database with strict transaction consistency, role-based access control, and audit logging.
- Avoid permanent dependence on `localhost` or any single cloud hosting vendor.

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | React, JavaScript (ES2022+), Vite, responsive business UI |
| **Backend** | Python 3.12+, FastAPI, SQLAlchemy 2.x, Pydantic v2, Alembic |
| **Database** | Cloud-hosted PostgreSQL (Supabase PostgreSQL initially; portable via standard `DATABASE_URL`) |
| **Deployment** | Independent Frontend (Vercel / static CDN), Backend (Dockerized FastAPI service), and PostgreSQL |
| **Source Control** | Git & GitHub |

---

## Architecture Summary

- **Modular Monolith Backend:** Domain-isolated modules inside a single FastAPI codebase (`auth`, `settings`, `locations`, `catalog`, `inventory`, `parties`, `purchases`, `sales`, `payments`, `cash_register`, `expenses`, `banking`, `accounting`, `gst`, `reports`, `ca_portal`, `audit`, `notifications`).
- **Multi-Location Ready:** `locations` master (shops, warehouses, godowns) integrated into inventory, billing, and transfers from Day 1, starting with one active shop/godown.
- **Immutable History + Transactional Projections:** `stock_movements`, `party_ledger_entries`, and `audit_logs` are append-only; `batch_balances` is updated atomically inside the same database transaction using row-level locks (`SELECT ... FOR UPDATE`).
- **Zero-Trust Client:** The React SPA never holds database credentials or communicates directly with PostgreSQL; all business logic, pricing, tax, stock, and permission checks are enforced server-side.

---

## Repository Structure (Planned)

> **Current Stage:** Planning and documentation only. No application packages, source code, or database tables exist yet.

```text
AdinathERP/
├── README.md
├── docs/
│   ├── ERP_REQUIREMENTS.md
│   ├── DEVELOPMENT_ROADMAP.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE_DESIGN.md
│   ├── SECURITY_PLAN.md
│   ├── DEPLOYMENT_PLAN.md
│   ├── TESTING_PLAN.md
│   └── DECISIONS.md
├── backend/                  # (Planned - Phase 0+) FastAPI modular monolith + Alembic
└── frontend/                 # (Planned - Phase 0+) React + JavaScript + Vite SPA
```

---

## Documentation Index

| Document | Purpose |
| :--- | :--- |
| [ERP Requirements](docs/ERP_REQUIREMENTS.md) | Business goals, 24-module catalog, agreed policy defaults, and open business questions (`PROPOSED` defaults) |
| [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md) | Phased delivery (Phases 0–4), module dependencies, print/cash-register scope, and review gates |
| [Architecture](docs/ARCHITECTURE.md) | System boundaries, modular monolith layout, inventory/ledger consistency, idempotency, and portability |
| [Database Design](docs/DATABASE_DESIGN.md) | Conceptual ER model, integrity constraints, concurrent balance initialization, and Alembic conventions |
| [Security Plan](docs/SECURITY_PLAN.md) | Auth strategy evaluation, RBAC, CA read-only controls, DB isolation, and audit logging |
| [Deployment Plan](docs/DEPLOYMENT_PLAN.md) | Dev/Staging/Prod isolation, independent cloud hosting, CI/CD, backups, and mandatory restore testing |
| [Testing Plan](docs/TESTING_PLAN.md) | Test pyramid, PostgreSQL concurrency/idempotency tests, ledger reconciliation, and release gates |
| [Decisions (ADRs)](docs/DECISIONS.md) | Architecture Decision Records capturing key technical choices and open evaluation gates |

---

## Core Development Rules

1. **Incremental Milestones:** Never generate the entire ERP at once; build and review one milestone/module at a time.
2. **Design Before Code:** Review database relationships and workflow specs before implementing any module.
3. **Strict Accounting & GST Gate:** Do not implement accounting or GST calculation code until a formal specification is documented, reviewed with the CA, and approved.
4. **Schema Discipline:** Every schema change must go through versioned Alembic migrations (`upgrade` and `downgrade`).
5. **No Demo/Mock Production Data:** Design for real business operations; never seed mock data into production paths.
6. **Secrets & Environment Isolation:** Keep secrets exclusively in backend environment variables; never expose database credentials in frontend code or commit `.env` files.
7. **Test Critical Logic:** Write automated unit and PostgreSQL integration tests for stock locking, unit conversion, idempotency, invoice numbering, allocations, and reversals.
8. **Verified Backups:** Backup setup is never considered complete until end-to-end restoration is tested on an isolated staging database.
