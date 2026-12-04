"""CLI bootstrap utility to seed baseline RBAC roles, business/location/FY, and Owner."""

import argparse
import getpass
import os

from app.core.config import get_settings
from app.core.database import (
    create_db_engine,
    create_session_factory,
    transactional_session,
)
from app.modules.auth.schemas import UserCreateRequest
from app.modules.auth.seed import seed_baseline_rbac
from app.modules.auth.service import create_user_account
from app.modules.settings.service import ensure_default_business_setup


def main() -> None:
    """Seed RBAC roles, initial business/location/FY, and optionally create an Owner user."""
    parser = argparse.ArgumentParser(
        description="Bootstrap RBAC roles, default business/shop/FY, and optional Owner account."
    )
    parser.add_argument("--owner-username", help="Initial OWNER username to create")
    parser.add_argument("--owner-name", help="Initial OWNER full name")
    parser.add_argument("--owner-email", default=None, help="Initial OWNER email (optional)")
    parser.add_argument(
        "--skip-business-init",
        action="store_true",
        help="Skip initializing default business, shop location, and financial year",
    )
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)

    try:
        with transactional_session(session_factory) as db:
            seed_baseline_rbac(db)
            if not args.skip_business_init:
                ensure_default_business_setup(db)
            if args.owner_username:
                password = os.environ.get("BOOTSTRAP_OWNER_PASSWORD") or getpass.getpass(
                    "Enter initial OWNER password (min 8 chars): "
                )
                create_user_account(
                    db,
                    UserCreateRequest(
                        username=args.owner_username,
                        full_name=args.owner_name or args.owner_username,
                        email=args.owner_email,
                        password=password,
                        role_codes=["OWNER"],
                    ),
                )
        print("Phase 0 RBAC & business foundation bootstrap completed.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
