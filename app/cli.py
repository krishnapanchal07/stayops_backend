from app.modules.inventory import models as inventory_models
"""Run from Backend: python -m app.cli seed | bootstrap | cleanup"""
import argparse
from getpass import getpass
from pathlib import Path

from sqlalchemy import delete, select

from app.core.security import now, password_hasher
from app.db.session import get_session_factory
from app.modules.auth.models import AuthSession, PasswordResetToken, User
from app.modules.auth.schemas import ProvisionInput, validate_password
from app.modules.auth.seed import seed_roles
from app.modules.properties import models as property_models  # register assignment FK


def main() -> None:
    parser = argparse.ArgumentParser(description="StayOps authentication administration")
    parser.add_argument("command", choices=["seed", "bootstrap", "cleanup", "seed-realistic-data"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--backup', action='store_true')
    mode.add_argument('--verify-logins', action='store_true')
    mode.add_argument('--audit', action='store_true')
    parser.add_argument('--database')
    parser.add_argument('--backup-report', type=Path)
    parser.add_argument('--archive-obsolete', action='store_true')
    args = parser.parse_args()
    command = args.command
    if command == 'seed-realistic-data':
        from app.phase9 import run
        run(args)
        return
    if args.dry_run or args.apply or args.backup or args.verify_logins or args.audit or args.database or args.backup_report or args.archive_obsolete:
        parser.error('Phase 9 options require seed-realistic-data.')
    with get_session_factory()() as db:
        if command == "cleanup":
            # Keep consumed refresh history until its entire session expires.
            db.execute(delete(AuthSession).where(AuthSession.expires_at < now()))
            db.execute(delete(PasswordResetToken).where(PasswordResetToken.expires_at < now()))
        else:
            seed_roles(db)
            if command == "bootstrap":
                # PostgreSQL advisory lock prevents concurrent first-admin bootstraps.
                from sqlalchemy import text
                db.execute(text("SELECT pg_advisory_xact_lock(782463910)"))
                if db.scalar(select(User.id).where(User.role_id == "SUPER_ADMIN").limit(1)):
                    raise SystemExit("A super-admin already exists. Use authenticated provisioning.")
                name, email = input("Full name: "), input("Email: ")
                password = getpass("Password (12-128 characters, letter and number): ")
                if password != getpass("Confirm password: "):
                    raise SystemExit("Passwords do not match.")
                record = ProvisionInput(full_name=name, email=email, role="SUPER_ADMIN")
                db.add(User(full_name=record.full_name, email=str(record.email), role_id=record.role,
                            password_hash=password_hasher.hash(validate_password(password))))
        db.commit()
    print("Completed.")


if __name__ == "__main__":
    main()
