"""In-place identity seeding CLI for transitioning existing users (e.g., 1 Dev, 1 Admin, 2 Staff) to Google OAuth + Outlook OTP."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.enums import AccountStatus, Role
from app.models.tables import AuditEvent, User, utcnow
from app.services.security_notification_service import send_onboarding_notification


def load_identity_entries(file_path: Path | None = None, mapping_json: str | None = None) -> list[dict[str, Any]]:
    if mapping_json:
        data = json.loads(mapping_json)
        if not isinstance(data, list):
            raise ValueError("--mapping-json must decode to a JSON list of objects.")
        return [dict(item) for item in data]
    if file_path is None:
        raise ValueError("Provide either --file (.json/.csv) or --mapping-json.")
    raw = file_path.read_text(encoding="utf-8")
    if file_path.suffix.lower() == ".csv":
        return [dict(row) for row in csv.DictReader(raw.splitlines())]
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("JSON mapping file must contain a top-level array.")
    return [dict(item) for item in data]


def apply_identity_seeding(
    db: Session,
    entries: list[dict[str, Any]],
    *,
    apply: bool = False,
    create_missing: bool = False,
    notify: bool = False,
) -> list[dict[str, Any]]:
    """Preview or apply dual-email + role mapping without ever deleting/recreating existing UUIDs."""
    settings = get_settings()
    report: list[dict[str, Any]] = []
    allowed_roles = {Role.DEV.value, Role.ADMIN.value, Role.STAFF.value}

    for entry in entries:
        email = str(entry.get("email") or "").strip().lower()
        google_email = str(entry.get("google_email") or "").strip().lower()
        otp_email = str(entry.get("otp_email") or "").strip().lower()
        alert_email = str(entry.get("alert_email") or otp_email or "").strip().lower() or None
        name = str(entry.get("name") or "").strip() or None
        role = str(entry.get("role") or "").strip().lower() or None

        if not email or "@" not in email:
            raise ValueError(f"Invalid primary account email in mapping entry: {entry!r}")
        if not google_email or "@" not in google_email:
            raise ValueError(f"Invalid google_email for {email}: {entry!r}")
        if not otp_email or "@" not in otp_email:
            raise ValueError(f"Invalid otp_email for {email}: {entry!r}")
        if role and role not in allowed_roles:
            raise ValueError(f"Invalid role '{role}' for {email}; expected dev|admin|staff.")

        user = db.scalar(select(User).where(func.lower(User.email) == email))
        if user is None and not create_missing:
            raise ValueError(f"Existing user '{email}' not found in public.users (pass --create-missing to insert).")

        mode = "update" if user is not None else "create"
        if user is None:
            user = User(
                email=email,
                name=name,
                password_hash="",
                role=role or Role.STAFF.value,
                status=AccountStatus.ACTIVE.value,
                google_email=google_email,
                otp_email=otp_email,
                alert_email=alert_email,
            )
            if apply:
                db.add(user)
                db.flush()
        else:
            if apply:
                if name is not None:
                    user.name = name
                if role is not None:
                    user.role = role
                if user.google_email != google_email:
                    user.google_sub = None
                    user.google_linked_at = None
                user.google_email = google_email
                user.otp_email = otp_email
                if alert_email:
                    user.alert_email = alert_email

        notified = False
        if apply and notify:
            rcpt = alert_email or otp_email
            ok, err = send_onboarding_notification(
                settings,
                recipient_email=rcpt,
                user_name=name or user.name,
                google_email=google_email,
                otp_email=otp_email,
                role=role or user.role,
                login_url=f"{settings.app_origin}/login",
            )
            if not ok:
                print(f"[WARN] Onboarding notification failed for {email} -> {rcpt}: {err}", file=sys.stderr)
            else:
                notified = True
                user.auth_notified_at = utcnow()

        if apply:
            db.add(
                AuditEvent(
                    actor_id=None,
                    action="cli.seed_auth_identity",
                    entity_type="user",
                    entity_id=user.id,
                    details={
                        "mode": mode,
                        "email": email,
                        "role": user.role,
                        "google_email": google_email,
                        "otp_email": otp_email,
                        "notified": notified,
                    },
                )
            )

        report.append(
            {
                "status": "APPLIED" if apply else "DRY-RUN",
                "mode": mode,
                "user_id": getattr(user, "id", "(new-uuid)"),
                "email": email,
                "name": name or user.name,
                "role": role or user.role,
                "google_email": google_email,
                "otp_email": otp_email,
                "notified": notified,
            }
        )

    if apply:
        db.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed Google OAuth & Outlook OTP identities onto RiskLocker users.")
    parser.add_argument("--file", type=Path, help="Path to JSON or CSV mapping file.")
    parser.add_argument("--mapping-json", type=str, help="Inline JSON list of user identity mappings.")
    parser.add_argument("--apply", action="store_true", help="Commit changes to database (default is dry-run).")
    parser.add_argument("--create-missing", action="store_true", help="Create missing users if email does not exist.")
    parser.add_argument("--notify", action="store_true", help="Send onboarding notification emails via Resend when --apply is set.")
    args = parser.parse_args(argv)

    entries = load_identity_entries(file_path=args.file, mapping_json=args.mapping_json)
    with SessionLocal() as db:
        results = apply_identity_seeding(
            db,
            entries,
            apply=bool(args.apply),
            create_missing=bool(args.create_missing),
            notify=bool(args.notify),
        )
    for row in results:
        print(
            f"[{row['status']}] {row['mode']} {row['email']} (role={row['role']}) -> google={row['google_email']} | otp={row['otp_email']} | notified={row['notified']}"
        )
    if not args.apply:
        print("Dry-run complete. Re-run with --apply to persist changes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
