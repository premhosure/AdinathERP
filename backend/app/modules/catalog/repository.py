"""Database repository primitives for catalog entities."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.modules.catalog.models import (
    Brand,
    Category,
    Product,
    ProductUnitPrice,
    Unit,
    UnitConversion,
)


def list_categories(db: Session) -> list[Category]:
    """List all categories ordered by name."""
    return list(db.scalars(select(Category).order_by(Category.name.asc())).all())


def get_category_by_id(db: Session, category_id: uuid.UUID) -> Category | None:
    """Fetch a category by ID."""
    return db.scalar(select(Category).where(Category.id == category_id))


def get_category_by_code_or_name(db: Session, *, code: str, name: str) -> Category | None:
    """Check existing category by normalized code or exact name."""
    return db.scalar(select(Category).where((Category.code == code) | (Category.name == name)))


def list_brands(db: Session) -> list[Brand]:
    """List all brands ordered by name."""
    return list(db.scalars(select(Brand).order_by(Brand.name.asc())).all())


def get_brand_by_id(db: Session, brand_id: uuid.UUID) -> Brand | None:
    """Fetch a brand by ID."""
    return db.scalar(select(Brand).where(Brand.id == brand_id))


def get_brand_by_code_or_name(db: Session, *, code: str, name: str) -> Brand | None:
    """Check existing brand by normalized code or exact name."""
    return db.scalar(select(Brand).where((Brand.code == code) | (Brand.name == name)))


def list_units(db: Session) -> list[Unit]:
    """List all units ordered by code."""
    return list(db.scalars(select(Unit).order_by(Unit.code.asc())).all())


def get_unit_by_id(db: Session, unit_id: uuid.UUID) -> Unit | None:
    """Fetch a unit by ID."""
    return db.scalar(select(Unit).where(Unit.id == unit_id))


def get_unit_by_code(db: Session, code: str) -> Unit | None:
    """Fetch a unit by uppercase code."""
    return db.scalar(select(Unit).where(Unit.code == code))


def list_products(db: Session, *, search: str | None = None) -> list[Product]:
    """List products with conversions and unit prices loaded."""
    stmt = (
        select(Product)
        .options(selectinload(Product.conversions), selectinload(Product.unit_prices))
        .order_by(Product.name.asc())
    )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            Product.name.ilike(term) | Product.sku.ilike(term) | Product.barcode.ilike(term)
        )
    return list(db.scalars(stmt).all())


def get_product_by_id(db: Session, product_id: uuid.UUID) -> Product | None:
    """Fetch a product by ID with conversions and unit prices loaded."""
    stmt = (
        select(Product)
        .options(selectinload(Product.conversions), selectinload(Product.unit_prices))
        .where(Product.id == product_id)
    )
    return db.scalar(stmt)


def get_product_by_sku_or_barcode(db: Session, *, sku: str, barcode: str | None) -> Product | None:
    """Check existing product by SKU or barcode."""
    cond = Product.sku == sku
    if barcode:
        cond = cond | (Product.barcode == barcode)
    return db.scalar(select(Product).where(cond))


def get_unit_conversion(
    db: Session, *, product_id: uuid.UUID, from_unit_id: uuid.UUID
) -> UnitConversion | None:
    """Fetch product-specific conversion for `from_unit_id`."""
    return db.scalar(
        select(UnitConversion).where(
            UnitConversion.product_id == product_id,
            UnitConversion.from_unit_id == from_unit_id,
        )
    )


def get_product_unit_price(
    db: Session, *, product_id: uuid.UUID, unit_id: uuid.UUID
) -> ProductUnitPrice | None:
    """Fetch product unit price entry."""
    return db.scalar(
        select(ProductUnitPrice).where(
            ProductUnitPrice.product_id == product_id,
            ProductUnitPrice.unit_id == unit_id,
        )
    )
