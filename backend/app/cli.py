"""Small operational CLI helpers."""

from __future__ import annotations

import argparse
import getpass

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.init_db import seed_defaults
from app.db.session import SessionLocal
from app.models.enums import AccountStatus, Role
from app.models.tables import User
from app.services.auth_service import bootstrap_dev_user


def _normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if "@" not in normalized or "." not in normalized.split("@")[-1]:
        raise ValueError("Please provide a valid email address.")
    return normalized


def init_db() -> None:
    settings = get_settings()
    with SessionLocal() as db:
        seed_defaults(db, settings)


def create_admin(email: str, password: str) -> None:
    init_db()
    with SessionLocal() as db:
        normalized_email = _normalize_email(email)
        user = db.scalar(select(User).where(User.email == normalized_email))
        action = "Updated"
        if user:
            user.role = Role.ADMIN.value
            user.status = AccountStatus.ACTIVE.value
            user.password_hash = hash_password(password)
        else:
            action = "Created"
            user = User(
                email=normalized_email,
                password_hash=hash_password(password),
                role=Role.ADMIN.value,
                status=AccountStatus.ACTIVE.value,
            )
            db.add(user)
        db.commit()
        print(f"{action} Admin account: {normalized_email}")


def bootstrap_dev(email: str) -> None:
    password = getpass.getpass("Dev account temporary password: ")
    confirmation = getpass.getpass("Confirm temporary password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    with SessionLocal() as db:
        user = bootstrap_dev_user(db, email, password)
        print(f"Created Dev account: {user.email}")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db")
    admin = sub.add_parser("create-admin")
    admin.add_argument("email")
    admin.add_argument("password")
    primary = sub.add_parser("bootstrap-dev")
    primary.add_argument("email")
    sub.add_parser("seed-identities")
    sub.add_parser("auth-breakglass")
    args, remainder = parser.parse_known_args()
    if args.command == "init-db":
        init_db()
    elif args.command == "create-admin":
        create_admin(args.email, args.password)
    elif args.command == "bootstrap-dev":
        bootstrap_dev(args.email)
    elif args.command == "seed-identities":
        from pathlib import Path
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "seed_auth_identities",
            Path(__file__).resolve().parents[2] / "commands" / "seed_auth_identities.py",
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)
        raise SystemExit(mod.main(remainder))
    elif args.command == "auth-breakglass":
        from pathlib import Path
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "auth_breakglass",
            Path(__file__).resolve().parents[2] / "commands" / "auth_breakglass.py",
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)
        raise SystemExit(mod.main(remainder))


if __name__ == "__main__":
    main()
