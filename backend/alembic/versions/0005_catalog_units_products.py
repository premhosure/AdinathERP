"""Create categories, brands, units, products, unit_conversions, and product_unit_prices.

Revision ID: 0005_catalog_units_products
Revises: 0004_audit_logs
Create Date: 2026-12-04 14:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_catalog_units_products"
down_revision: str | None = "0004_audit_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Phase 1.1 catalog, unit, conversion, and multi-unit pricing tables."""
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("default_track_batches", sa.Boolean(), nullable=False),
        sa.Column("default_track_expiry", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("code", name=op.f("uq_categories_code")),
        sa.UniqueConstraint("name", name=op.f("uq_categories_name")),
    )

    op.create_table(
        "brands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brands")),
        sa.UniqueConstraint("code", name=op.f("uq_brands_code")),
        sa.UniqueConstraint("name", name=op.f("uq_brands_name")),
    )

    op.create_table(
        "units",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("is_fractional_allowed", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_units")),
        sa.UniqueConstraint("code", name=op.f("uq_units_code")),
    )

    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("barcode", sa.String(length=64), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=True),
        sa.Column("base_unit_id", sa.Uuid(), nullable=False),
        sa.Column("hsn_sac_code", sa.String(length=16), nullable=True),
        sa.Column("track_batches", sa.Boolean(), nullable=False),
        sa.Column("track_expiry", sa.Boolean(), nullable=False),
        sa.Column("near_expiry_alert_days", sa.Integer(), nullable=False),
        sa.Column("min_stock_alert_qty", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "NOT (track_expiry AND NOT track_batches)",
            name=op.f("ck_products_expiry_requires_batch_tracking"),
        ),
        sa.CheckConstraint(
            "near_expiry_alert_days > 0",
            name=op.f("ck_products_near_expiry_alert_days_positive"),
        ),
        sa.CheckConstraint(
            "min_stock_alert_qty >= 0",
            name=op.f("ck_products_min_stock_alert_qty_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["base_unit_id"],
            ["units.id"],
            name=op.f("fk_products_base_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["brand_id"],
            ["brands.id"],
            name=op.f("fk_products_brand_id_brands"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_products_category_id_categories"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.UniqueConstraint("barcode", name=op.f("uq_products_barcode")),
        sa.UniqueConstraint("sku", name=op.f("uq_products_sku")),
    )
    op.create_index("ix_products_category_id", "products", ["category_id"], unique=False)
    op.create_index("ix_products_name", "products", ["name"], unique=False)

    op.create_table(
        "unit_conversions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("from_unit_id", sa.Uuid(), nullable=False),
        sa.Column("to_base_unit_id", sa.Uuid(), nullable=False),
        sa.Column("conversion_factor", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "conversion_factor > 0",
            name=op.f("ck_unit_conversions_conversion_factor_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["from_unit_id"],
            ["units.id"],
            name=op.f("fk_unit_conversions_from_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_unit_conversions_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["to_base_unit_id"],
            ["units.id"],
            name=op.f("fk_unit_conversions_to_base_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unit_conversions")),
        sa.UniqueConstraint(
            "product_id",
            "from_unit_id",
            name="uq_unit_conversions_product_from",
        ),
    )

    op.create_table(
        "product_unit_prices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("mrp", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("default_selling_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cost_floor_per_unit", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("tax_inclusive_flag", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "mrp IS NULL OR mrp >= 0",
            name=op.f("ck_product_unit_prices_mrp_non_negative"),
        ),
        sa.CheckConstraint(
            "default_selling_price >= 0",
            name=op.f("ck_product_unit_prices_default_selling_price_non_negative"),
        ),
        sa.CheckConstraint(
            "cost_floor_per_unit IS NULL OR cost_floor_per_unit >= 0",
            name=op.f("ck_product_unit_prices_cost_floor_non_negative"),
        ),
        sa.CheckConstraint(
            "cost_floor_per_unit IS NULL OR default_selling_price >= cost_floor_per_unit",
            name=op.f("ck_product_unit_prices_selling_price_meets_cost_floor"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_unit_prices_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"],
            ["units.id"],
            name=op.f("fk_product_unit_prices_unit_id_units"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_unit_prices")),
        sa.UniqueConstraint(
            "product_id",
            "unit_id",
            name="uq_product_unit_prices_product_unit",
        ),
    )


def downgrade() -> None:
    """Drop Phase 1.1 catalog, unit, conversion, and multi-unit pricing tables."""
    op.drop_table("product_unit_prices")
    op.drop_table("unit_conversions")
    op.drop_index("ix_products_name", table_name="products")
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_table("products")
    op.drop_table("units")
    op.drop_table("brands")
    op.drop_table("categories")
