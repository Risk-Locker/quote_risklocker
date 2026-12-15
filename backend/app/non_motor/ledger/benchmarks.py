"""DB-driven Non-Motor clause rules, settings loaders, and rolling ETA benchmarks."""

from __future__ import annotations

from statistics import median
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.non_motor.domain.flexible_dates import DEFAULT_THRESHOLDS
from app.non_motor.extraction.clause_classifier import DEFAULT_CHARGEABLE_RULES
from app.non_motor.models import NonMotorClauseRule, NonMotorSessionDocument, NonMotorSetting

DEFAULT_MUST_CHECK_POLICY: dict[str, Any] = {
    "strict_char_diff_fields": [
        "location_no",
        "risk_location",
        "piam_code",
        "occupied_as",
        "total_sum_insured",
        "gross_premium",
        "total_payable",
    ]
}


def load_clause_rules(db: Session) -> list[dict[str, Any]]:
    """Load active and inactive DB clause rules, falling back to seeded defaults."""
    rows = list(db.scalars(select(NonMotorClauseRule).order_by(NonMotorClauseRule.code.asc())).all())
    if not rows:
        return [dict(r, id=f"default-{idx}", is_active=True, notes="") for idx, r in enumerate(DEFAULT_CHARGEABLE_RULES)]
    return [
        {
            "id": str(r.id),
            "code": r.code,
            "normalized_code": r.normalized_code,
            "aliases": list(r.aliases or []),
            "title": r.title,
            "charge_type": r.charge_type,
            "match_base_prefix": bool(r.match_base_prefix),
            "notes": r.notes or "",
            "is_active": bool(r.is_active),
        }
        for r in rows
    ]


def load_nm_settings(db: Session) -> dict[str, Any]:
    """Load Non-Motor portal configuration keys from `nm_settings`."""
    rows = list(db.scalars(select(NonMotorSetting)).all())
    out: dict[str, Any] = {
        "renewal_thresholds": dict(DEFAULT_THRESHOLDS),
        "must_check_policy": dict(DEFAULT_MUST_CHECK_POLICY),
    }
    for row in rows:
        if isinstance(row.value, dict):
            out[row.key] = row.value
    return out


def get_historical_benchmarks(db: Session) -> dict[str, float]:
    """Compute rolling median sec_per_batch from recent ready documents for honest ETA."""
    docs = list(
        db.scalars(
            select(NonMotorSessionDocument)
            .where(
                NonMotorSessionDocument.deleted_at.is_(None),
                NonMotorSessionDocument.extraction_status == "ready",
            )
            .order_by(desc(NonMotorSessionDocument.updated_at))
            .limit(20)
        ).all()
    )
    per_batch: list[float] = []
    for doc in docs:
        meta = doc.extraction_meta or {}
        spb = meta.get("sec_per_batch")
        if isinstance(spb, (int, float)) and 1.0 <= float(spb) <= 60.0:
            per_batch.append(float(spb))
        elif isinstance(meta.get("duration_seconds"), (int, float)) and int(meta.get("batches_processed") or 0) > 0:
            est = float(meta["duration_seconds"]) / max(1, int(meta["batches_processed"]))
            if 1.0 <= est <= 60.0:
                per_batch.append(est)
    return {
        "sec_per_triage_chunk": 3.5,
        "sec_per_operative_batch": round(float(median(per_batch)), 2) if per_batch else 5.5,
    }
