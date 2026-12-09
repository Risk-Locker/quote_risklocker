"""SSH Break-Glass emergency recovery CLI for RiskLocker enterprise authentication & bans."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.tables import AuditEvent, SecurityBan, SecurityPolicy, User, utcnow
from app.services.realtime_pg_bridge import notify_security_sync
from app.services.security_ban_service import ban_cache
from app.services.security_policy_service import (
    get_security_policy,
    invalidate_policy_cache,
    serialize_security_policy,
)


def rollback_to_transition(db: Session, reason: str = "SSH break-glass rollback") -> str:
    row = db.get(SecurityPolicy, 1)
    if row is None:
        row = SecurityPolicy(id=1, auth_mode="transition")
        db.add(row)
    prev = row.auth_mode
    row.auth_mode = "transition"
    row.updated_at = utcnow()
    db.add(
        AuditEvent(
            actor_id=None,
            action="cli.breakglass_rollback_transition",
            entity_type="security_policy",
            entity_id="1",
            details={"from": prev, "to": "transition", "reason": reason},
        )
    )
    db.commit()
    invalidate_policy_cache()
    notify_security_sync({"type": "policy_updated"})
    return f"Policy auth_mode switched {prev} -> transition."


def unban_value(db: Session, value: str, *, ban_type: str | None = None, reason: str = "SSH break-glass unban") -> int:
    clean = value.strip().lower()
    stmt = select(SecurityBan).where(
        SecurityBan.is_active.is_(True),
        func.lower(SecurityBan.ban_value) == clean,
    )
    if ban_type:
        stmt = stmt.where(SecurityBan.ban_type == ban_type.strip().lower())
    rows = db.scalars(stmt).all()
    now = utcnow()
    for b in rows:
        b.is_active = False
        b.lifted_at = now
        b.lift_reason = reason[:300]
        ban_cache.remove_entry_memory(b.ban_type, b.ban_value)
    if rows:
        db.add(
            AuditEvent(
                actor_id=None,
                action="cli.breakglass_unban",
                entity_type="security_ban",
                details={"value": clean, "count": len(rows), "reason": reason},
            )
        )
        db.commit()
        notify_security_sync({"type": "bans_changed"})
    return len(rows)


def clear_google_sub(db: Session, email: str, reason: str = "SSH break-glass clear google_sub") -> bool:
    clean = email.strip().lower()
    user = db.scalar(
        select(User).where(
            (func.lower(User.email) == clean) | (func.lower(User.google_email) == clean)
        )
    )
    if user is None:
        return False
    user.google_sub = None
    user.google_linked_at = None
    db.add(
        AuditEvent(
            actor_id=None,
            action="cli.breakglass_clear_google_sub",
            entity_type="user",
            entity_id=user.id,
            details={"email": user.email, "google_email": user.google_email, "reason": reason},
        )
    )
    db.commit()
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RiskLocker Auth & SOC SSH Break-Glass CLI")
    parser.add_argument("--show-policy", action="store_true", help="Print active security_policies configuration.")
    parser.add_argument("--rollback-transition", action="store_true", help="Immediately restore auth_mode=transition.")
    parser.add_argument("--unban", type=str, help="Lift active security bans matching IP, email, prefix, or device hash.")
    parser.add_argument("--ban-type", type=str, default=None, help="Optional ban_type filter with --unban.")
    parser.add_argument("--clear-google-sub", type=str, help="Clear pinned google_sub for user email/google_email.")
    parser.add_argument("--reason", type=str, default="SSH break-glass recovery")
    args = parser.parse_args(argv)

    if not any([args.show_policy, args.rollback_transition, args.unban, args.clear_google_sub]):
        parser.print_help()
        return 1

    with SessionLocal() as db:
        if args.rollback_transition:
            print(rollback_to_transition(db, reason=args.reason))
        if args.unban:
            lifted = unban_value(db, args.unban, ban_type=args.ban_type, reason=args.reason)
            print(f"Lifted {lifted} active ban(s) for '{args.unban}'.")
        if args.clear_google_sub:
            ok = clear_google_sub(db, args.clear_google_sub, reason=args.reason)
            print(f"Cleared google_sub for '{args.clear_google_sub}': {ok}")
        if args.show_policy:
            snap = get_security_policy(db, bypass_cache=True)
            print(json.dumps(serialize_security_policy(snap), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
