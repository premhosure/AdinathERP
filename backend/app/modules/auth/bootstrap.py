"""CLI bootstrap utility to seed baseline RBAC roles and optionally create the Owner."""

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


def main() -> None:
    """Seed baseline RBAC roles/permissions and optionally create an initial Owner user."""
    parser = argparse.ArgumentParser(description="Bootstrap RBAC roles and optional Owner account.")
    parser.add_argument("--owner-username", help="Initial OWNER username to create")
    parser.add_argument("--owner-name", help="Initial OWNER full name")
    parser.add_argument("--owner-email", default=None, help="Initial OWNER email (optional)")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)

    try:
        with transactional_session(session_factory) as db:
            seed_baseline_rbac(db)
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
        print("RBAC baseline bootstrap completed.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
