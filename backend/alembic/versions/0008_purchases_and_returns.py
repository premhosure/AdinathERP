"""Create purchase_invoices, purchase_invoice_items, purchase_returns, and purchase_return_items.

Revision ID: 0008_purchases_and_returns
Revises: 0007_parties_ledgers
Create Date: 2026-12-04 16:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_purchases_and_returns"
down_revision: str | Sequence[str] | None = "0007_parties_ledgers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 2.2 purchase invoice and purchase return tables."""
    op.create_table(
        "purchase_invoices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("financial_year_id", sa.Uuid(), nullable=False),
        sa.Column("document_number", sa.String(length=64), nullable=False),
        sa.Column("supplier_invoice_no", sa.String(length=64), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("subtotal_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("round_off_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("balance_due", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("reversal_of_document_id", sa.Uuid(), nullable=True),
        sa.Column("reversal_reason", sa.Text(), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.Uuid(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('POSTED', 'REVERSED')",
            name=op.f("ck_purchase_invoices_purchase_invoice_status_valid"),
        ),
        sa.CheckConstraint(
            "subtotal_amount >= 0 AND discount_amount >= 0 AND total_amount >= 0",
            name=op.f("ck_purchase_invoices_purchase_invoice_amounts_non_negative"),
        ),
        sa.CheckConstraint(
            "paid_amount >= 0 AND balance_due >= 0 AND balance_due <= total_amount",
            name=op.f("ck_purchase_invoices_purchase_invoice_balance_bounded"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_purchase_invoices_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["financial_year_id"],
            ["financial_years.id"],
            name=op.f("fk_purchase_invoices_financial_year_id_financial_years"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_purchase_invoices_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversal_of_document_id"],
            ["purchase_invoices.id"],
            name=op.f("fk_purchase_invoices_reversal_of_document_id_purchase_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversed_by"],
            ["users.id"],
            name=op.f("fk_purchase_invoices_reversed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_purchase_invoices_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_purchase_invoices")),
        sa.UniqueConstraint(
            "financial_year_id",
            "document_number",
            name="uq_purchase_invoices_fy_doc_number",
        ),
    )
    op.create_index(
        "ix_purchase_invoices_supplier_date",
        "purchase_invoices",
        ["supplier_id", "invoice_date"],
        unique=False,
    )

    op.create_table(
        "purchase_invoice_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purchase_invoice_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("entered_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("base_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_discount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_total", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.CheckConstraint(
            "entered_quantity > 0 AND base_quantity > 0",
            name=op.f("ck_purchase_invoice_items_purchase_item_qty_positive"),
        ),
        sa.CheckConstraint(
            "unit_cost >= 0 AND line_discount >= 0 AND line_total >= 0",
            name=op.f("ck_purchase_invoice_items_purchase_item_amounts_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["product_batches.id"],
            name=op.f("fk_purchase_invoice_items_batch_id_product_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_purchase_invoice_items_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_invoice_id"],
            ["purchase_invoices.id"],
            name=op.f("fk_purchase_invoice_items_purchase_invoice_id_purchase_invoices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["units.id"],
            name=op.f("fk_purchase_invoice_items_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_purchase_invoice_items")),
    )

    op.create_table(
        "purchase_returns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("financial_year_id", sa.Uuid(), nullable=False),
        sa.Column("original_invoice_id", sa.Uuid(), nullable=True),
        sa.Column("document_number", sa.String(length=64), nullable=False),
        sa.Column("return_date", sa.Date(), nullable=False),
        sa.Column("stock_status", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reversal_of_document_id", sa.Uuid(), nullable=True),
        sa.Column("reversal_reason", sa.Text(), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name=op.f("ck_purchase_returns_purchase_return_stock_status_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('POSTED', 'REVERSED')",
            name=op.f("ck_purchase_returns_purchase_return_status_valid"),
        ),
        sa.CheckConstraint(
            "total_amount >= 0",
            name=op.f("ck_purchase_returns_purchase_return_total_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_purchase_returns_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["financial_year_id"],
            ["financial_years.id"],
            name=op.f("fk_purchase_returns_financial_year_id_financial_years"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_purchase_returns_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["original_invoice_id"],
            ["purchase_invoices.id"],
            name=op.f("fk_purchase_returns_original_invoice_id_purchase_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversal_of_document_id"],
            ["purchase_returns.id"],
            name=op.f("fk_purchase_returns_reversal_of_document_id_purchase_returns"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversed_by"],
            ["users.id"],
            name=op.f("fk_purchase_returns_reversed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_purchase_returns_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_purchase_returns")),
        sa.UniqueConstraint(
            "financial_year_id",
            "document_number",
            name="uq_purchase_returns_fy_doc_number",
        ),
    )

    op.create_table(
        "purchase_return_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purchase_return_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("entered_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("base_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_total", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.CheckConstraint(
            "entered_quantity > 0 AND base_quantity > 0",
            name=op.f("ck_purchase_return_items_purchase_return_item_qty_positive"),
        ),
        sa.CheckConstraint(
            "unit_cost >= 0 AND line_total >= 0",
            name=op.f("ck_purchase_return_items_purchase_return_item_amounts_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["product_batches.id"],
            name=op.f("fk_purchase_return_items_batch_id_product_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_purchase_return_items_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_return_id"],
            ["purchase_returns.id"],
            name=op.f("fk_purchase_return_items_purchase_return_id_purchase_returns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["units.id"],
            name=op.f("fk_purchase_return_items_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_purchase_return_items")),
    )


def downgrade() -> None:
    """Drop Phase 2.2 purchase return and purchase invoice tables cleanly."""
    op.drop_table("purchase_return_items")
    op.drop_table("purchase_returns")
    op.drop_table("purchase_invoice_items")
    op.drop_index("ix_purchase_invoices_supplier_date", table_name="purchase_invoices")
    op.drop_table("purchase_invoices")
