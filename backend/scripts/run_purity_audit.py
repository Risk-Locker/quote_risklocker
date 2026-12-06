"""CLI runner for read-only historical AI & DB Purity Audit."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.tables import AIPurityAuditRun, new_id
from app.services.ai_purity_audit_service import (
    run_deterministic_purity_audit,
    run_multimodal_purity_audit_batch,
    summarize_audit_run,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run read-only Risklocker Purity Audit.")
    parser.add_argument(
        "--mode",
        choices=("deterministic_only", "multimodal_suspicious", "multimodal_full"),
        default="deterministic_only",
    )
    parser.add_argument("--max-sessions", type=int, default=50)
    parser.add_argument("--pace-seconds", type=float, default=1.5)
    args = parser.parse_args()

    settings = get_settings()
    with SessionLocal() as db:
        if args.mode == "deterministic_only":
            run = run_deterministic_purity_audit(db, mode="deterministic_only")
        else:
            run_row = AIPurityAuditRun(id=new_id(), mode=args.mode, status="queued")
            db.add(run_row)
            db.commit()
            run = run_multimodal_purity_audit_batch(
                db,
                run_id=run_row.id,
                settings=settings,
                max_sessions=args.max_sessions,
                pace_seconds=args.pace_seconds,
                only_suspicious=(args.mode != "multimodal_full"),
            )
        summary = summarize_audit_run(db, run)
        print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
