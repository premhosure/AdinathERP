"""Create customers, suppliers, opening_balances, and append-only party_ledger_entries tables.

Revision ID: 0007_parties_ledgers
Revises: 0006_batches_inventory
Create Date: 2026-12-04 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_parties_ledgers"
down_revision: str | Sequence[str] | None = "0006_batches_inventory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 2.1 party master, opening balance, and immutable subledger tables."""
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("gstin", sa.String(length=15), nullable=True),
        sa.Column("state_code", sa.String(length=10), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("credit_limit", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("credit_days", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "credit_limit >= 0",
            name=op.f("ck_customers_credit_limit_non_negative"),
        ),
        sa.CheckConstraint(
            "credit_days >= 0",
            name=op.f("ck_customers_credit_days_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customers")),
        sa.UniqueConstraint("code", name=op.f("uq_customers_code")),
    )
    op.create_index("ix_customers_name", "customers", ["name"], unique=False)
    op.create_index("ix_customers_phone", "customers", ["phone"], unique=False)

    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("gstin", sa.String(length=15), nullable=True),
        sa.Column("state_code", sa.String(length=10), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("payment_terms_days", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "payment_terms_days >= 0",
            name=op.f("ck_suppliers_payment_terms_days_non_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppliers")),
        sa.UniqueConstraint("code", name=op.f("uq_suppliers_code")),
    )
    op.create_index("ix_suppliers_name", "suppliers", ["name"], unique=False)

    op.create_table(
        "opening_balances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("party_type", sa.String(length=20), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("financial_year_id", sa.Uuid(), nullable=False),
        sa.Column("reference_no", sa.String(length=64), nullable=True),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("balance_due", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("is_legacy_bill", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "party_type IN ('CUSTOMER', 'SUPPLIER')",
            name=op.f("ck_opening_balances_opening_party_type_valid"),
        ),
        sa.CheckConstraint(
            "direction IN ('DEBIT', 'CREDIT')",
            name=op.f("ck_opening_balances_opening_direction_valid"),
        ),
        sa.CheckConstraint(
            "amount > 0",
            name=op.f("ck_opening_balances_opening_amount_positive"),
        ),
        sa.CheckConstraint(
            "balance_due >= 0 AND balance_due <= amount",
            name=op.f("ck_opening_balances_opening_balance_due_bounded"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_opening_balances_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["financial_year_id"],
            ["financial_years.id"],
            name=op.f("fk_opening_balances_financial_year_id_financial_years"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_opening_balances")),
    )
    op.create_index(
        "ix_opening_balances_party",
        "opening_balances",
        ["party_type", "party_id"],
        unique=False,
    )
    op.create_index(
        "uq_opening_balances_party_ref",
        "opening_balances",
        ["party_type", "party_id", "financial_year_id", "reference_no"],
        unique=True,
        postgresql_where=sa.text("reference_no IS NOT NULL"),
    )

    op.create_table(
        "party_ledger_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("party_type", sa.String(length=20), nullable=False),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("financial_year_id", sa.Uuid(), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("debit_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("credit_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("reversal_of_entry_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "party_type IN ('CUSTOMER', 'SUPPLIER')",
            name=op.f("ck_party_ledger_entries_ledger_party_type_valid"),
        ),
        sa.CheckConstraint(
            "debit_amount >= 0 AND credit_amount >= 0",
            name=op.f("ck_party_ledger_entries_ledger_amounts_non_negative"),
        ),
        sa.CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)",
            name=op.f("ck_party_ledger_entries_ledger_single_sided_entry"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_party_ledger_entries_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["financial_year_id"],
            ["financial_years.id"],
            name=op.f("fk_party_ledger_entries_financial_year_id_financial_years"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversal_of_entry_id"],
            ["party_ledger_entries.id"],
            name=op.f("fk_party_ledger_entries_reversal_of_entry_id_party_ledger_entries"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_party_ledger_entries")),
    )
    op.create_index(
        "ix_party_ledger_party_date",
        "party_ledger_entries",
        ["party_type", "party_id", "entry_date", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_party_ledger_reversal_of",
        "party_ledger_entries",
        ["reversal_of_entry_id"],
        unique=True,
        postgresql_where=sa.text("reversal_of_entry_id IS NOT NULL"),
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_party_ledger_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'party_ledger_entries is append-only; % operations are forbidden', TG_OP
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_party_ledger_no_update_delete
            BEFORE UPDATE OR DELETE ON party_ledger_entries
            FOR EACH ROW
            EXECUTE FUNCTION prevent_party_ledger_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_party_ledger_no_truncate
            BEFORE TRUNCATE ON party_ledger_entries
            FOR EACH STATEMENT
            EXECUTE FUNCTION prevent_party_ledger_mutation();
        """
    )
    op.execute("REVOKE ALL ON TABLE party_ledger_entries FROM PUBLIC;")
    op.execute("GRANT SELECT, INSERT ON TABLE party_ledger_entries TO erp_app_role;")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE party_ledger_entries FROM erp_app_role;")


def downgrade() -> None:
    """Drop Phase 2.1 party master and ledger tables cleanly."""
    op.execute("DROP TRIGGER IF EXISTS trg_party_ledger_no_truncate ON party_ledger_entries;")
    op.execute("DROP TRIGGER IF EXISTS trg_party_ledger_no_update_delete ON party_ledger_entries;")
    op.execute("DROP FUNCTION IF EXISTS prevent_party_ledger_mutation();")
    op.drop_index("uq_party_ledger_reversal_of", table_name="party_ledger_entries")
    op.drop_index("ix_party_ledger_party_date", table_name="party_ledger_entries")
    op.drop_table("party_ledger_entries")
    op.drop_index("uq_opening_balances_party_ref", table_name="opening_balances")
    op.drop_index("ix_opening_balances_party", table_name="opening_balances")
    op.drop_table("opening_balances")
    op.drop_index("ix_suppliers_name", table_name="suppliers")
    op.drop_table("suppliers")
    op.drop_index("ix_customers_phone", table_name="customers")
    op.drop_index("ix_customers_name", table_name="customers")
    op.drop_table("customers")
