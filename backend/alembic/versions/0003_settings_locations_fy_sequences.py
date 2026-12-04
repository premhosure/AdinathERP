"""Create businesses, locations, financial_years, and document_sequences tables.

Revision ID: 0003_settings_locations_fy_sequences
Revises: 0002_auth_rbac_idempotency
Create Date: 2026-12-04 13:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_settings_locations_fy"
down_revision: str | None = "0002_auth_rbac_idempotency"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 0.5 business settings, locations, financial years, and sequence tables."""
    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=False),
        sa.Column("trade_name", sa.String(length=200), nullable=False),
        sa.Column("state_code", sa.String(length=10), nullable=True),
        sa.Column("gstin", sa.String(length=15), nullable=True),
        sa.Column("base_currency", sa.String(length=3), nullable=False),
        sa.Column("settings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_singleton", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "is_singleton = true",
            name=op.f("ck_businesses_business_singleton_only"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_businesses")),
        sa.UniqueConstraint("is_singleton", name="uq_businesses_singleton"),
    )

    op.create_table(
        "locations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("location_type", sa.String(length=20), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "location_type IN ('SHOP', 'WAREHOUSE', 'GODOWN')",
            name=op.f("ck_locations_location_type_valid"),
        ),
        sa.CheckConstraint(
            "NOT (is_default AND NOT is_active)",
            name=op.f("ck_locations_default_location_must_be_active"),
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_locations_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_locations")),
        sa.UniqueConstraint("business_id", "code", name="uq_locations_business_code"),
    )
    op.create_index(
        "uq_locations_single_default",
        "locations",
        ["business_id"],
        unique=True,
        postgresql_where=sa.text("is_default IS TRUE"),
    )

    op.create_table(
        "financial_years",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_closed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "end_date > start_date",
            name=op.f("ck_financial_years_end_date_after_start_date"),
        ),
        sa.CheckConstraint(
            "NOT (is_closed AND is_active)",
            name=op.f("ck_financial_years_closed_fy_cannot_be_active"),
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_financial_years_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_years")),
        sa.UniqueConstraint("business_id", "code", name="uq_financial_years_business_code"),
    )
    op.create_index(
        "uq_financial_years_single_active",
        "financial_years",
        ["business_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE"),
    )

    op.create_table(
        "document_sequences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("financial_year_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("document_type", sa.String(length=32), nullable=False),
        sa.Column("prefix", sa.String(length=32), nullable=False),
        sa.Column("current_number", sa.Integer(), nullable=False),
        sa.Column("padding_length", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "document_type IN ("
            "'SALES_INVOICE', 'BILL_OF_SUPPLY', 'CREDIT_NOTE', 'DEBIT_NOTE', "
            "'PURCHASE_INVOICE', 'PURCHASE_RETURN', 'PAYMENT_RECEIPT', "
            "'PAYMENT_PAYOUT', 'STOCK_TRANSFER')",
            name=op.f("ck_document_sequences_document_type_valid"),
        ),
        sa.CheckConstraint(
            "current_number >= 0",
            name=op.f("ck_document_sequences_current_number_non_negative"),
        ),
        sa.CheckConstraint(
            "padding_length >= 1 AND padding_length <= 10",
            name=op.f("ck_document_sequences_padding_length_range"),
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_document_sequences_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["financial_year_id"],
            ["financial_years.id"],
            name=op.f("fk_document_sequences_financial_year_id_financial_years"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_document_sequences_location_id_locations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_sequences")),
        sa.UniqueConstraint(
            "business_id",
            "financial_year_id",
            "document_type",
            "location_id",
            name="uq_document_sequences_scope",
            postgresql_nulls_not_distinct=True,
        ),
    )

    op.create_foreign_key(
        "fk_user_roles_location_scope_id_locations",
        "user_roles",
        "locations",
        ["location_scope_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Drop Phase 0.5 business settings, locations, financial years, and sequence tables."""
    op.drop_constraint(
        "fk_user_roles_location_scope_id_locations",
        "user_roles",
        type_="foreignkey",
    )
    op.drop_table("document_sequences")
    op.drop_index("uq_financial_years_single_active", table_name="financial_years")
    op.drop_table("financial_years")
    op.drop_index("uq_locations_single_default", table_name="locations")
    op.drop_table("locations")
    op.drop_table("businesses")
