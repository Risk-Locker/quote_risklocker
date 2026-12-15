"""In-app notification records for invitations, role changes, and account status events."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.enums import AccountStatus, NotificationEventType, Role
from app.models.tables import Notification, UploadedFile, UploadRun, User


def create_notification(
    db: Session,
    recipient_id: str,
    event_type: str,
    title: str,
    body: str,
    delivery_state: str = "sent",
    delivery_error: str | None = None,
    audit_event_id: str | None = None,
    portal: str = "platform",
) -> Notification:
    clean_portal = portal if portal in ("platform", "motor", "non_motor") else "platform"
    notification = Notification(
        recipient_id=recipient_id,
        event_type=event_type,
        title=title,
        body=body,
        delivery_state=delivery_state,
        delivery_error=delivery_error,
        audit_event_id=audit_event_id,
        portal=clean_portal,
    )
    db.add(notification)
    db.flush()
    return notification


def _portal_filter_values(portal: str | None) -> list[str] | None:
    clean = (portal or "").strip().lower()
    if clean == "motor":
        return ["motor", "platform"]
    if clean == "non_motor":
        return ["non_motor", "platform"]
    if clean == "platform":
        return ["platform"]
    return None


def get_notifications(db: Session, user_id: str, *, portal: str | None = None) -> list[Notification]:
    stmt = select(Notification).where(Notification.recipient_id == user_id)
    allowed = _portal_filter_values(portal)
    if allowed:
        stmt = stmt.where(Notification.portal.in_(allowed))
    return list(db.scalars(stmt.order_by(Notification.created_at.desc())).all())


def get_unread_count(db: Session, user_id: str, *, portal: str | None = None) -> int:
    stmt = select(Notification).where(
        Notification.recipient_id == user_id,
        Notification.read_at.is_(None),
    )
    allowed = _portal_filter_values(portal)
    if allowed:
        stmt = stmt.where(Notification.portal.in_(allowed))
    return len(list(db.scalars(stmt).all()))


def mark_read(db: Session, notification_id: str, user_id: str) -> Notification:
    notification = db.get(Notification, notification_id)
    if not notification:
        raise AppError("Notification not found.", 404)
    if notification.recipient_id != user_id:
        raise AppError("Notification not found.", 404)
    from datetime import datetime, timezone

    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    return notification


def mark_all_read(db: Session, user_id: str) -> int:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    updated = 0
    notifications = list(
        db.scalars(
            select(Notification).where(
                Notification.recipient_id == user_id,
                Notification.read_at.is_(None),
            )
        ).all()
    )
    for notification in notifications:
        notification.read_at = now
        updated += 1
    if updated:
        db.commit()
    return updated


def serialize_notification(notification: Notification) -> dict:
    return {
        "id": notification.id,
        "event_type": notification.event_type,
        "title": notification.title,
        "body": notification.body,
        "portal": getattr(notification, "portal", "platform") or "platform",
        "read_at": notification.read_at.isoformat() if notification.read_at else None,
        "delivery_state": notification.delivery_state,
        "created_at": notification.created_at.isoformat(),
    }


def notify_extraction_job_failed(
    db: Session,
    *,
    job: object,
    upload_run_id: str | None,
    error_code: str,
    error_message: str,
) -> int:
    """Create in-app notifications for the uploader and active admins/super-admins on permanent job failure."""
    filename = "quotation.pdf"
    ufile_id = getattr(job, "uploaded_file_id", None)
    if ufile_id:
        ufile = db.get(UploadedFile, ufile_id)
        if ufile and getattr(ufile, "original_filename", None):
            filename = str(ufile.original_filename)

    run_title = None
    run_owner_id = None
    if upload_run_id:
        run = db.get(UploadRun, upload_run_id)
        if run:
            run_title = getattr(run, "title", None)
            run_owner_id = getattr(run, "owner_id", None)

    recipient_ids: set[str] = set()
    job_owner_id = getattr(job, "owner_id", None) or run_owner_id
    if job_owner_id:
        recipient_ids.add(str(job_owner_id))

    admin_rows = list(
        db.scalars(
            select(User).where(
                User.status == AccountStatus.ACTIVE.value,
                User.role.in_([Role.DEV.value, Role.ADMIN.value]),
            )
        ).all()
    )
    for admin_user in admin_rows:
        if getattr(admin_user, "id", None):
            recipient_ids.add(str(admin_user.id))

    if not recipient_ids:
        return 0

    valid_recipients = list(
        db.scalars(
            select(User.id).where(
                User.id.in_(list(recipient_ids)),
                User.status == AccountStatus.ACTIVE.value,
            )
        ).all()
    )
    if not valid_recipients:
        return 0

    safe_title = f"Upload failed: {filename}"[:200]
    batch_note = f"Batch: {run_title}\n" if run_title else ""
    body = (
        f"File: {filename}\n"
        f"{batch_note}"
        f"Code: {error_code}\n"
        f"Reason: {error_message}"
    )

    created = 0
    for rid in valid_recipients:
        create_notification(
            db,
            recipient_id=str(rid),
            event_type=NotificationEventType.EXTRACTION_JOB_FAILED.value,
            title=safe_title,
            body=body,
        )
        created += 1
    db.commit()
    return created
