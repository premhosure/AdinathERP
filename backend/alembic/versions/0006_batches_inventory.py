"""Create product_batches, stock_movements, batch_balances, and stock_transfers tables.

Revision ID: 0006_batches_inventory
Revises: 0005_catalog_units_products
Create Date: 2026-12-04 14:56:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_batches_inventory"
down_revision: str | None = "0005_catalog_units_products"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 1.2 batch and atomic multi-location inventory tables."""
    op.create_table(
        "product_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("batch_number", sa.String(length=64), nullable=False),
        sa.Column("mfg_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column(
            "purchase_cost_per_base_unit",
            sa.Numeric(precision=14, scale=4),
            nullable=False,
        ),
        sa.Column("mrp", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("is_blocked", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "purchase_cost_per_base_unit >= 0",
            name=op.f("ck_product_batches_purchase_cost_non_negative"),
        ),
        sa.CheckConstraint(
            "mrp IS NULL OR mrp >= 0",
            name=op.f("ck_product_batches_batch_mrp_non_negative"),
        ),
        sa.CheckConstraint(
            "mfg_date IS NULL OR expiry_date IS NULL OR expiry_date >= mfg_date",
            name=op.f("ck_product_batches_expiry_after_mfg_date"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_batches_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_batches")),
        sa.UniqueConstraint(
            "product_id",
            "batch_number",
            name="uq_product_batches_product_batch",
        ),
    )
    op.create_index(
        "ix_product_batches_expiry_date",
        "product_batches",
        ["expiry_date"],
        unique=False,
    )

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("stock_status", sa.String(length=20), nullable=False),
        sa.Column("movement_type", sa.String(length=32), nullable=False),
        sa.Column("entered_unit_id", sa.Uuid(), nullable=False),
        sa.Column("entered_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("base_quantity_delta", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("paired_movement_group_id", sa.Uuid(), nullable=True),
        sa.Column("reference_type", sa.String(length=40), nullable=False),
        sa.Column("reference_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reversal_of_movement_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name=op.f("ck_stock_movements_stock_movement_status_valid"),
        ),
        sa.CheckConstraint(
            "movement_type IN ("
            "'OPENING_STOCK', 'PURCHASE_IN', 'SALE_OUT', 'SALES_RETURN_IN', "
            "'PURCHASE_RETURN_OUT', 'TRANSFER_OUT', 'TRANSFER_IN', "
            "'STATUS_TRANSFER_OUT', 'STATUS_TRANSFER_IN', 'ADJUSTMENT', "
            "'EXPIRED_WRITE_OFF', 'DAMAGED_WRITE_OFF', 'REVERSAL')",
            name=op.f("ck_stock_movements_stock_movement_type_valid"),
        ),
        sa.CheckConstraint(
            "entered_quantity > 0",
            name=op.f("ck_stock_movements_entered_quantity_positive"),
        ),
        sa.CheckConstraint(
            "base_quantity_delta != 0",
            name=op.f("ck_stock_movements_base_quantity_delta_nonzero"),
        ),
        sa.CheckConstraint(
            "(movement_type NOT IN ('STATUS_TRANSFER_OUT', 'STATUS_TRANSFER_IN')) "
            "OR paired_movement_group_id IS NOT NULL",
            name=op.f("ck_stock_movements_status_transfer_requires_paired_group"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["product_batches.id"],
            name=op.f("fk_stock_movements_batch_id_product_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_stock_movements_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["entered_unit_id"],
            ["units.id"],
            name=op.f("fk_stock_movements_entered_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_stock_movements_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_movements_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversal_of_movement_id"],
            ["stock_movements.id"],
            name=op.f("fk_stock_movements_reversal_of_movement_id_stock_movements"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_movements")),
    )
    op.create_index(
        "ix_stock_movements_balance_key",
        "stock_movements",
        ["location_id", "product_id", "batch_id", "stock_status"],
        unique=False,
    )
    op.create_index(
        "ix_stock_movements_paired_group",
        "stock_movements",
        ["paired_movement_group_id"],
        unique=False,
    )
    op.create_index(
        "uq_stock_movements_reversal_of",
        "stock_movements",
        ["reversal_of_movement_id"],
        unique=True,
        postgresql_where=sa.text("reversal_of_movement_id IS NOT NULL"),
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_stock_movement_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'stock_movements is append-only; % operations are forbidden', TG_OP
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_stock_movements_no_update_delete
            BEFORE UPDATE OR DELETE ON stock_movements
            FOR EACH ROW
            EXECUTE FUNCTION prevent_stock_movement_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_stock_movements_no_truncate
            BEFORE TRUNCATE ON stock_movements
            FOR EACH STATEMENT
            EXECUTE FUNCTION prevent_stock_movement_mutation();
        """
    )
    op.execute("REVOKE ALL ON TABLE stock_movements FROM PUBLIC;")
    op.execute("GRANT SELECT, INSERT ON TABLE stock_movements TO erp_app_role;")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE stock_movements FROM erp_app_role;")

    op.create_table(
        "batch_balances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("stock_status", sa.String(length=20), nullable=False),
        sa.Column("quantity_on_hand", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name=op.f("ck_batch_balances_batch_balance_status_valid"),
        ),
        sa.CheckConstraint(
            "quantity_on_hand >= 0",
            name=op.f("ck_batch_balances_quantity_on_hand_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["product_batches.id"],
            name=op.f("fk_batch_balances_batch_id_product_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f("fk_batch_balances_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_batch_balances_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_batch_balances")),
        sa.UniqueConstraint(
            "location_id",
            "product_id",
            "batch_id",
            "stock_status",
            name="uq_batch_balances_key",
            postgresql_nulls_not_distinct=True,
        ),
    )

    op.create_table(
        "stock_transfers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("transfer_number", sa.String(length=64), nullable=True),
        sa.Column("from_location_id", sa.Uuid(), nullable=False),
        sa.Column("to_location_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "from_location_id != to_location_id",
            name=op.f("ck_stock_transfers_transfer_distinct_locations"),
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'DISPATCHED', 'RECEIVED', 'CANCELLED')",
            name=op.f("ck_stock_transfers_transfer_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_stock_transfers_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["from_location_id"],
            ["locations.id"],
            name=op.f("fk_stock_transfers_from_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["to_location_id"],
            ["locations.id"],
            name=op.f("fk_stock_transfers_to_location_id_locations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_transfers")),
        sa.UniqueConstraint("transfer_number", name=op.f("uq_stock_transfers_transfer_number")),
    )

    op.create_table(
        "stock_transfer_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("transfer_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("stock_status", sa.String(length=20), nullable=False),
        sa.Column("entered_unit_id", sa.Uuid(), nullable=False),
        sa.Column("entered_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("base_quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.CheckConstraint(
            "stock_status IN ('SELLABLE', 'QUARANTINE', 'DAMAGED', 'EXPIRED')",
            name=op.f("ck_stock_transfer_items_transfer_item_status_valid"),
        ),
        sa.CheckConstraint(
            "entered_quantity > 0",
            name=op.f("ck_stock_transfer_items_transfer_entered_qty_positive"),
        ),
        sa.CheckConstraint(
            "base_quantity > 0",
            name=op.f("ck_stock_transfer_items_transfer_base_qty_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["product_batches.id"],
            name=op.f("fk_stock_transfer_items_batch_id_product_batches"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["entered_unit_id"],
            ["units.id"],
            name=op.f("fk_stock_transfer_items_entered_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_transfer_items_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["transfer_id"],
            ["stock_transfers.id"],
            name=op.f("fk_stock_transfer_items_transfer_id_stock_transfers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_transfer_items")),
    )


def downgrade() -> None:
    """Drop Phase 1.2 batch and atomic multi-location inventory tables."""
    op.drop_table("stock_transfer_items")
    op.drop_table("stock_transfers")
    op.drop_table("batch_balances")
    op.execute("DROP TRIGGER IF EXISTS trg_stock_movements_no_truncate ON stock_movements;")
    op.execute("DROP TRIGGER IF EXISTS trg_stock_movements_no_update_delete ON stock_movements;")
    op.execute("DROP FUNCTION IF EXISTS prevent_stock_movement_mutation();")
    op.drop_index("uq_stock_movements_reversal_of", table_name="stock_movements")
    op.drop_index("ix_stock_movements_paired_group", table_name="stock_movements")
    op.drop_index("ix_stock_movements_balance_key", table_name="stock_movements")
    op.drop_table("stock_movements")
    op.drop_index("ix_product_batches_expiry_date", table_name="product_batches")
    op.drop_table("product_batches")
