# Backend Domain Modules

Each ERP domain lives under `backend/app/modules/<domain>/` with strict layering:

- `router.py` — HTTP routing, Pydantic validation, RBAC guards, `Idempotency-Key` extraction
- `service.py` — Authoritative business logic and explicit transaction boundaries
- `models.py` — SQLAlchemy 2.x ORM models and database constraints
- `schemas.py` — Pydantic v2 request/response schemas
- `repository.py` — SQLAlchemy queries and row-locking (`SELECT ... FOR UPDATE`)

Domains will be added incrementally per `docs/DEVELOPMENT_ROADMAP.md`:
- **Phase 0:** `auth`, `settings`, `locations`, `audit`
- **Phase 1:** `catalog`, `inventory`
- **Phase 2:** `parties`, `purchases`, `sales`, `payments`, `cash_register`
- **Phase 3 (Spec & CA Gated):** `expenses`, `banking`, `accounting`, `gst`
- **Phase 4:** `reports`, `ca_portal`, `notifications`
