"""CLI for creating encrypted backups and executing isolated Staging restore drills."""

import argparse
import json
import os
from dataclasses import asdict

from app.core.config import get_settings
from app.ops.backup import (
    build_storage_from_settings,
    create_and_upload_backup,
    generate_backup_key,
    run_restore_drill,
)


def main() -> None:
    """Dispatch backup, restore-drill, and keygen subcommands."""
    parser = argparse.ArgumentParser(description="Adinath ERP Backup & Restore Drill CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("keygen", help="Generate a 256-bit AES-GCM backup encryption key")

    backup_cmd = sub.add_parser("backup", help="Create encrypted pg_dump and upload off-site")
    backup_cmd.add_argument("--source-url", default=None, help="Override source DATABASE_URL")
    backup_cmd.add_argument("--env-label", default=None, help="Environment label for backup ID")

    drill_cmd = sub.add_parser(
        "restore-drill",
        help="Download, verify checksum, decrypt, restore to Staging DB, and verify Phase 0 tables",
    )
    drill_cmd.add_argument("--manifest-key", required=True, help="Storage key of .manifest.json")
    drill_cmd.add_argument(
        "--target-url",
        default=None,
        help="Target isolated Staging/test DATABASE_URL (or STAGING_DATABASE_URL env var)",
    )
    drill_cmd.add_argument(
        "--target-env",
        default="staging",
        choices=["staging", "test"],
        help="Target environment label (production is forbidden)",
    )

    args = parser.parse_args()

    if args.command == "keygen":
        print(generate_backup_key())
        return

    settings = get_settings()
    if not settings.backup_encryption_key:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY must be configured.")

    storage = build_storage_from_settings(settings)

    if args.command == "backup":
        source_url = args.source_url or settings.database_url
        if not source_url:
            raise RuntimeError("Source DATABASE_URL is required.")
        manifest = create_and_upload_backup(
            source_database_url=source_url,
            environment=args.env_label or settings.app_env.value,
            encryption_key=settings.backup_encryption_key,
            storage=storage,
            prefix=settings.backup_s3_prefix,
        )
        print(json.dumps(asdict(manifest), indent=2))
        return

    if args.command == "restore-drill":
        target_url = args.target_url or os.environ.get("STAGING_DATABASE_URL")
        if not target_url:
            raise RuntimeError(
                "Target Staging/test URL is required via --target-url or STAGING_DATABASE_URL."
            )
        report = run_restore_drill(
            manifest_key=args.manifest_key,
            target_database_url=target_url,
            target_environment=args.target_env,
            encryption_key=settings.backup_encryption_key,
            storage=storage,
        )
        print(json.dumps(asdict(report), indent=2))


if __name__ == "__main__":
    main()
