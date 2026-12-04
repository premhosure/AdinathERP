"""Idempotent system RBAC role and permission seeding (configuration only, no demo users)."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import Permission, Role, RolePermission

BASELINE_PERMISSIONS: tuple[tuple[str, str, str], ...] = (
    ("users:read", "auth", "View staff and CA user accounts"),
    ("users:write", "auth", "Create or update user accounts and role assignments"),
    ("roles:read", "auth", "View system roles and permission definitions"),
    ("auth:revoke_sessions", "auth", "Revoke active login sessions for any user"),
    ("settings:read", "settings", "View business settings, locations, and financial years"),
    ("settings:write", "settings", "Manage business settings, locations, and financial years"),
    ("catalog:read", "catalog", "View categories, brands, units, products, and pricing"),
    ("catalog:write", "catalog", "Create or update catalog items, conversions, and pricing"),
    ("inventory:read", "inventory", "View stock balances, batches, and near-expiry alerts"),
    (
        "inventory:write",
        "inventory",
        "Create batches, opening/inward stock, transfers, and status moves",
    ),
    ("inventory:adjust", "inventory", "Execute controlled stock adjustments and write-offs"),
    (
        "parties:read",
        "parties",
        "View customers, suppliers, credit status, opening balances, and party ledgers",
    ),
    ("parties:write", "parties", "Create and update customers, suppliers, and opening balances"),
    (
        "parties:override_credit",
        "parties",
        "Authorize customer credit-limit or overdue overrides (Q7)",
    ),
    ("purchases:read", "purchases", "View purchase invoices and purchase returns"),
    ("purchases:write", "purchases", "Post purchase invoices, inward stock, and supplier returns"),
    (
        "purchases:reverse",
        "purchases",
        "Reverse posted purchase documents and post legacy unlinked returns",
    ),
    ("audit:read", "audit", "View immutable audit log records"),
    ("reports:read", "reports", "View compliance and financial reports"),
)

BASELINE_ROLES: tuple[dict[str, object], ...] = (
    {
        "code": "OWNER",
        "name": "Owner / Super Admin",
        "description": "Full operational, configuration, user management, and override authority.",
        "default_max_discount_pct": Decimal("100.00"),
        "is_read_only": False,
        "permissions": [
            "users:read",
            "users:write",
            "roles:read",
            "auth:revoke_sessions",
            "settings:read",
            "settings:write",
            "catalog:read",
            "catalog:write",
            "inventory:read",
            "inventory:write",
            "inventory:adjust",
            "parties:read",
            "parties:write",
            "parties:override_credit",
            "purchases:read",
            "purchases:write",
            "purchases:reverse",
            "audit:read",
            "reports:read",
        ],
    },
    {
        "code": "SHOP_MANAGER",
        "name": "Shop Manager",
        "description": "Daily operations supervisor with elevated discount and override caps.",
        "default_max_discount_pct": Decimal("15.00"),
        "is_read_only": False,
        "permissions": [
            "users:read",
            "roles:read",
            "settings:read",
            "catalog:read",
            "catalog:write",
            "inventory:read",
            "inventory:write",
            "inventory:adjust",
            "parties:read",
            "parties:write",
            "parties:override_credit",
            "purchases:read",
            "purchases:write",
            "purchases:reverse",
            "reports:read",
        ],
    },
    {
        "code": "BILLING_STAFF",
        "name": "Billing / Counter Staff",
        "description": "Counter sales and collection within configured discount limits.",
        "default_max_discount_pct": Decimal("5.00"),
        "is_read_only": False,
        "permissions": ["catalog:read", "inventory:read", "parties:read", "parties:write"],
    },
    {
        "code": "GODOWN_CLERK",
        "name": "Inventory / Godown Clerk",
        "description": "Stock inwarding, batch tracking, transfers, and quarantine handling.",
        "default_max_discount_pct": Decimal("0.00"),
        "is_read_only": False,
        "permissions": [
            "catalog:read",
            "inventory:read",
            "inventory:write",
            "parties:read",
            "purchases:read",
            "purchases:write",
        ],
    },
    {
        "code": "CA",
        "name": "Chartered Accountant (Read-Only)",
        "description": "Restricted read-only access to compliance reports scoped by FY.",
        "default_max_discount_pct": Decimal("0.00"),
        "is_read_only": True,
        "permissions": [
            "catalog:read",
            "inventory:read",
            "parties:read",
            "purchases:read",
            "reports:read",
        ],
    },
)


def seed_baseline_rbac(db: Session) -> None:
    """Idempotently ensure baseline system roles and permissions exist."""
    existing_perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    for code, module, description in BASELINE_PERMISSIONS:
        if code not in existing_perms:
            perm = Permission(code=code, module=module, description=description)
            db.add(perm)
            existing_perms[code] = perm

    db.flush()

    existing_roles = {r.code: r for r in db.scalars(select(Role)).all()}
    for spec in BASELINE_ROLES:
        code = str(spec["code"])
        role = existing_roles.get(code)
        if role is None:
            role = Role(
                code=code,
                name=str(spec["name"]),
                description=str(spec["description"]),
                default_max_discount_pct=spec["default_max_discount_pct"],  # type: ignore[arg-type]
                is_read_only=bool(spec["is_read_only"]),
                is_system=True,
            )
            db.add(role)
            db.flush()
            existing_roles[code] = role

        current_perm_ids = {
            rp.permission_id
            for rp in db.scalars(
                select(RolePermission).where(RolePermission.role_id == role.id)
            ).all()
        }
        for perm_code in spec["permissions"]:  # type: ignore[attr-defined]
            perm = existing_perms[perm_code]
            if perm.id not in current_perm_ids:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    db.flush()
