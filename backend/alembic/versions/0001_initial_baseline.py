"""Initial baseline migration for Alembic version tracking.

Revision ID: 0001_initial_baseline
Revises:
Create Date: 2026-12-04 10:50:00
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_initial_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Initialize Alembic migration tracking table without domain tables yet."""


def downgrade() -> None:
    """Revert baseline migration."""
