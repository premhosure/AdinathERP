# Adinath ERP Backend

Modular monolith backend built with FastAPI, Pydantic v2, SQLAlchemy 2.x, and Alembic.

## Local Setup (Docker PostgreSQL + Python 3.14)

```bat
:: 1. Start local PostgreSQL 16 (from repo root)
docker compose up -d postgres

:: 2. Create Python 3.14 virtual environment and install dependencies
cd backend
py -3.14 -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
copy .env.example .env

:: 3. Run initial Alembic migration
.venv\Scripts\alembic upgrade head
```

## Verification Commands

```bat
.venv\Scripts\ruff check .
.venv\Scripts\ruff format --check .
.venv\Scripts\pytest -v
.venv\Scripts\uvicorn app.main:app --reload
```
