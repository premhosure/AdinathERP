"""Authoritative catalog logic, exact Decimal unit conversions, and Q10 cost-floor guard."""

import uuid
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.audit.service import AuditContext, record_audit_event
from app.modules.catalog import repository
from app.modules.catalog.models import (
    Brand,
    Category,
    Product,
    ProductUnitPrice,
    Unit,
    UnitConversion,
)
from app.modules.catalog.schemas import (
    BrandCreateRequest,
    BrandRead,
    CategoryCreateRequest,
    CategoryRead,
    ProductCreateRequest,
    ProductRead,
    ProductUnitPriceRead,
    ProductUnitPriceUpsertRequest,
    UnitConversionRead,
    UnitConversionUpsertRequest,
    UnitCreateRequest,
    UnitRead,
)

QTY_QUANT = Decimal("0.0001")
PRICE_QUANT = Decimal("0.01")


def list_categories(db: Session) -> list[CategoryRead]:
    """Return all product categories."""
    return [CategoryRead.model_validate(item) for item in repository.list_categories(db)]


def create_category(
    db: Session,
    payload: CategoryCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> CategoryRead:
    """Create a product category inside the caller's transaction."""
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if repository.get_category_by_code_or_name(db, code=code, name=name) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Category code or name already exists.",
        )

    category = Category(
        code=code,
        name=name,
        default_track_batches=payload.default_track_batches,
        default_track_expiry=payload.default_track_expiry,
    )
    db.add(category)
    db.flush()
    result = CategoryRead.model_validate(category)
    record_audit_event(
        db,
        action="CATEGORY_CREATED",
        entity_type="category",
        entity_id=category.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_brands(db: Session) -> list[BrandRead]:
    """Return all product brands."""
    return [BrandRead.model_validate(item) for item in repository.list_brands(db)]


def create_brand(
    db: Session,
    payload: BrandCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> BrandRead:
    """Create a brand inside the caller's transaction."""
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if repository.get_brand_by_code_or_name(db, code=code, name=name) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Brand code or name already exists.",
        )

    brand = Brand(code=code, name=name)
    db.add(brand)
    db.flush()
    result = BrandRead.model_validate(brand)
    record_audit_event(
        db,
        action="BRAND_CREATED",
        entity_type="brand",
        entity_id=brand.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_units(db: Session) -> list[UnitRead]:
    """Return all measurement units."""
    return [UnitRead.model_validate(item) for item in repository.list_units(db)]


def create_unit(
    db: Session,
    payload: UnitCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> UnitRead:
    """Create a measurement unit inside the caller's transaction."""
    code = payload.code.strip().upper()
    if repository.get_unit_by_code(db, code) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Unit code '{code}' already exists.",
        )

    unit = Unit(
        code=code,
        name=payload.name.strip(),
        is_fractional_allowed=payload.is_fractional_allowed,
    )
    db.add(unit)
    db.flush()
    result = UnitRead.model_validate(unit)
    record_audit_event(
        db,
        action="UNIT_CREATED",
        entity_type="unit",
        entity_id=unit.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def list_products(db: Session, *, search: str | None = None) -> list[ProductRead]:
    """Return products with conversions and pricing."""
    items = repository.list_products(db, search=search)
    return [ProductRead.model_validate(item) for item in items]


def create_product(
    db: Session,
    payload: ProductCreateRequest,
    *,
    audit_ctx: AuditContext | None = None,
) -> ProductRead:
    """Create a catalog product inside the caller's transaction."""
    sku = payload.sku.strip().upper()
    barcode = payload.barcode.strip() if payload.barcode else None

    if repository.get_product_by_sku_or_barcode(db, sku=sku, barcode=barcode) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product SKU or barcode already exists.",
        )

    if repository.get_category_by_id(db, payload.category_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
    if payload.brand_id is not None and repository.get_brand_by_id(db, payload.brand_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand not found.")
    if repository.get_unit_by_id(db, payload.base_unit_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Base unit not found.")

    product = Product(
        sku=sku,
        barcode=barcode,
        name=payload.name.strip(),
        category_id=payload.category_id,
        brand_id=payload.brand_id,
        base_unit_id=payload.base_unit_id,
        hsn_sac_code=payload.hsn_sac_code.strip() if payload.hsn_sac_code else None,
        track_batches=payload.track_batches,
        track_expiry=payload.track_expiry,
        near_expiry_alert_days=payload.near_expiry_alert_days,
        min_stock_alert_qty=payload.min_stock_alert_qty.quantize(QTY_QUANT, rounding=ROUND_HALF_UP),
    )
    db.add(product)
    db.flush()

    loaded = repository.get_product_by_id(db, product.id)
    if loaded is None:
        raise RuntimeError("Failed to reload newly created product.")
    result = ProductRead.model_validate(loaded)
    record_audit_event(
        db,
        action="PRODUCT_CREATED",
        entity_type="product",
        entity_id=product.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        after_state=result.model_dump(mode="json"),
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    return result


def upsert_unit_conversion(
    db: Session,
    *,
    product_id: uuid.UUID,
    payload: UnitConversionUpsertRequest,
    audit_ctx: AuditContext | None = None,
) -> UnitConversionRead:
    """Create or update a unit-to-base conversion multiplier for a product."""
    product = repository.get_product_by_id(db, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if payload.from_unit_id == product.base_unit_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Base unit already has an implicit 1.0000 conversion factor.",
        )
    if repository.get_unit_by_id(db, payload.from_unit_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found.")

    factor = payload.conversion_factor.quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
    if factor <= Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="conversion_factor must be positive.",
        )

    existing = repository.get_unit_conversion(
        db, product_id=product.id, from_unit_id=payload.from_unit_id
    )
    before = (
        UnitConversionRead.model_validate(existing).model_dump(mode="json") if existing else None
    )
    if existing is None:
        existing = UnitConversion(
            product_id=product.id,
            from_unit_id=payload.from_unit_id,
            to_base_unit_id=product.base_unit_id,
            conversion_factor=factor,
            is_active=True,
        )
        db.add(existing)
    else:
        existing.to_base_unit_id = product.base_unit_id
        existing.conversion_factor = factor
        existing.is_active = True

    db.flush()
    after = UnitConversionRead.model_validate(existing).model_dump(mode="json")
    record_audit_event(
        db,
        action="UNIT_CONVERSION_SAVED",
        entity_type="unit_conversion",
        entity_id=existing.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(existing)
    return UnitConversionRead.model_validate(existing)


def upsert_product_unit_price(
    db: Session,
    *,
    product_id: uuid.UUID,
    payload: ProductUnitPriceUpsertRequest,
    audit_ctx: AuditContext | None = None,
) -> ProductUnitPriceRead:
    """Create or update per-unit pricing enforcing Q10 hard-block cost floor."""
    product = repository.get_product_by_id(db, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    if payload.unit_id != product.base_unit_id:
        conversion = repository.get_unit_conversion(
            db, product_id=product.id, from_unit_id=payload.unit_id
        )
        if conversion is None or not conversion.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Configure a unit conversion for this unit before setting its price.",
            )

    selling_price = payload.default_selling_price.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)
    mrp = (
        payload.mrp.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)
        if payload.mrp is not None
        else None
    )
    cost_floor = (
        payload.cost_floor_per_unit.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)
        if payload.cost_floor_per_unit is not None
        else None
    )

    if cost_floor is not None and selling_price < cost_floor:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Selling price cannot be below unit cost floor (Q10 hard block).",
        )

    existing = repository.get_product_unit_price(db, product_id=product.id, unit_id=payload.unit_id)
    before = (
        ProductUnitPriceRead.model_validate(existing).model_dump(mode="json") if existing else None
    )
    if existing is None:
        existing = ProductUnitPrice(
            product_id=product.id,
            unit_id=payload.unit_id,
            mrp=mrp,
            default_selling_price=selling_price,
            cost_floor_per_unit=cost_floor,
            tax_inclusive_flag=payload.tax_inclusive_flag,
            is_active=True,
        )
        db.add(existing)
    else:
        existing.mrp = mrp
        existing.default_selling_price = selling_price
        existing.cost_floor_per_unit = cost_floor
        existing.tax_inclusive_flag = payload.tax_inclusive_flag
        existing.is_active = True

    db.flush()
    after = ProductUnitPriceRead.model_validate(existing).model_dump(mode="json")
    record_audit_event(
        db,
        action="PRODUCT_PRICE_SAVED",
        entity_type="product_unit_price",
        entity_id=existing.id,
        actor_user_id=audit_ctx.actor_user_id if audit_ctx else None,
        before_state=before,
        after_state=after,
        ip_address=audit_ctx.ip_address if audit_ctx else None,
        user_agent=audit_ctx.user_agent if audit_ctx else None,
    )
    db.commit()
    db.refresh(existing)
    return ProductUnitPriceRead.model_validate(existing)


def convert_to_base_quantity(
    db: Session,
    *,
    product_id: uuid.UUID,
    unit_id: uuid.UUID,
    quantity: Decimal,
) -> Decimal:
    """Convert an entered unit quantity to exact base-unit quantity (NUMERIC(14, 4))."""
    if quantity <= Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Quantity must be greater than zero.",
        )

    product = repository.get_product_by_id(db, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    unit = repository.get_unit_by_id(db, unit_id)
    if unit is None or not unit.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active unit not found.")

    if not unit.is_fractional_allowed and quantity != quantity.to_integral_value():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Fractional quantity is not allowed for unit '{unit.code}'.",
        )

    if unit.id == product.base_unit_id:
        multiplier = Decimal("1.0000")
    else:
        conversion = repository.get_unit_conversion(db, product_id=product.id, from_unit_id=unit.id)
        if (
            conversion is None
            or not conversion.is_active
            or conversion.to_base_unit_id != product.base_unit_id
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"No active unit conversion from '{unit.code}' to base unit.",
            )
        multiplier = conversion.conversion_factor

    return (quantity * multiplier).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
