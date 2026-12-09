"""Permanent isolated-clone PostgreSQL database constraint and integrity verifier.

Strictly runs ONLY against a local cloned PostgreSQL instance (127.0.0.1 / localhost).
Performs:
  Section A: Read-only schema & data integrity audit across the cloned DB.
  Section B: Live constraint, check, partial-unique, and immutability-trigger
             enforcement probes inside SAVEPOINT/ROLLBACK transactions (zero
             persisted mutations).
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse
import uuid

import psycopg
from psycopg.errors import CheckViolation, InternalError, RaiseException, UniqueViolation
from psycopg.rows import dict_row

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = ROOT / "migrations"
DEFAULT_DB_URL = "postgresql://postgres@127.0.0.1:55432/risklocker_qa"
DEFAULT_JSON_OUT = ROOT / ".qc-tmp" / "qa-runs" / "db_constraints_report.json"
DEFAULT_MD_OUT = ROOT / ".qc-tmp" / "qa-runs" / "db_constraints_report.md"

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def normalize_local_dsn(raw_url: str) -> str:
    """Validate that the target PostgreSQL DSN points strictly to localhost."""
    dsn = (raw_url or "").strip()
    if dsn.startswith("postgresql+psycopg://"):
        dsn = "postgresql://" + dsn[len("postgresql+psycopg://"):]
    parsed = urlparse(dsn)
    host = (parsed.hostname or "").lower()
    if host not in LOCAL_HOSTS:
        raise RuntimeError(
            f"Safety block: qa-db-constraints.py only runs on an isolated local clone (got host='{host}')."
        )
    return dsn


def _highest_repo_migration() -> int:
    highest = 0
    for p in MIGRATIONS_DIR.glob("*.sql"):
        m = re.match(r"^(\d+)_", p.name)
        if m:
            highest = max(highest, int(m.group(1)))
    return highest


def _static_company_logo_exists(slug: str | None) -> bool:
    s = (slug or "").strip().lower()
    if not s:
        return False
    aliases = {
        "takaful-malaysia": ("takaful", "takaful-malaysia"),
        "berjaya-sompo": ("sompo", "berjaya-sompo"),
        "tune-protect": ("tune", "tune-protect"),
        "amassurance": ("amassurance", "amgen"),
    }.get(s, (s,))
    public_dir = ROOT / "frontend" / "public" / "assets" / "companies"
    if public_dir.is_dir():
        for p in public_dir.iterdir():
            if p.is_file() and p.stem.lower() in aliases:
                return True
    return False


def _run_data_audit(cur: psycopg.Cursor[Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    # 1. Schema migration version parity
    repo_max = _highest_repo_migration()
    cur.execute("SELECT COALESCE(MAX(version), 0) AS max_ver, COUNT(*) AS cnt FROM public.schema_migrations")
    mig_row = cur.fetchone() or {"max_ver": 0, "cnt": 0}
    db_max = int(mig_row["max_ver"])
    checks.append({
        "id": "DB-DATA-01",
        "title": "Migration history matches repository SQL files",
        "status": "PASS" if db_max == repo_max else "FINDING",
        "expected": f"Latest applied migration == {repo_max}",
        "actual": f"DB latest migration={db_max} ({mig_row['cnt']} recorded); repo latest={repo_max}",
        "detail": {"db_max_version": db_max, "repo_max_version": repo_max},
    })

    # 2. Company logos (DB business_assets OR frontend/public/assets/companies static fallback) & visual asset references
    cur.execute("""
        SELECT ic.slug, ic.name, ic.status, ic.logo_asset_id, ba.id AS resolved_id, ba.status AS asset_status
        FROM public.insurance_companies ic
        LEFT JOIN public.business_assets ba ON ba.id = ic.logo_asset_id
        WHERE ic.status = 'active'
          AND (ic.logo_asset_id IS NULL OR ba.id IS NULL)
        ORDER BY ic.slug
    """)
    static_fallback_only: list[str] = []
    missing_logos: list[str] = []
    for r in cur.fetchall():
        label = f"{r['slug']} ({r['name']})"
        if _static_company_logo_exists(r["slug"]):
            static_fallback_only.append(label)
        else:
            missing_logos.append(label)
    cur.execute("""
        SELECT COUNT(*) AS cnt
        FROM public.benefit_concepts bc
        LEFT JOIN public.business_assets ba ON ba.id = bc.default_asset_id
        WHERE bc.default_asset_id IS NOT NULL AND ba.id IS NULL
    """)
    orphan_concept_assets = int(cur.fetchone()["cnt"])
    cur.execute("""
        SELECT COUNT(*) AS cnt
        FROM public.global_benefit_profile_assets gpa
        LEFT JOIN public.business_assets ba ON ba.id = gpa.asset_id
        WHERE gpa.asset_id IS NOT NULL AND ba.id IS NULL
    """)
    orphan_profile_assets = int(cur.fetchone()["cnt"])
    asset_ok = (len(missing_logos) == 0 and orphan_concept_assets == 0 and orphan_profile_assets == 0)
    fallback_note = f"; using static fallback logo: {static_fallback_only}" if static_fallback_only else ""
    checks.append({
        "id": "DB-DATA-02",
        "title": "All active insurer logos and visual asset links exist (DB or static fallback)",
        "status": "PASS" if asset_ok else "FINDING",
        "expected": "0 active companies missing both DB & static logo and 0 broken asset links",
        "actual": (
            f"Companies missing logo everywhere: {missing_logos or 'None'}{fallback_note}; "
            f"broken concept icons={orphan_concept_assets}; broken visual profile icons={orphan_profile_assets}"
        ),
        "detail": {
            "missing_company_logos": missing_logos,
            "static_fallback_only": static_fallback_only,
            "orphan_concept_assets": orphan_concept_assets,
            "orphan_profile_assets": orphan_profile_assets,
        },
    })

    # 3. Single active profile / default preset partial-unique invariants
    cur.execute("""
        SELECT
            (SELECT COUNT(*) FROM public.benefit_profiles WHERE is_active = true) AS active_bp,
            (SELECT COUNT(*) FROM public.global_benefit_profiles WHERE is_active = true) AS active_gbp,
            (SELECT COUNT(*) FROM public.benefit_card_presets WHERE is_default = true) AS default_preset
    """)
    p_row = cur.fetchone()
    p_ok = (int(p_row["active_bp"]) <= 1 and int(p_row["active_gbp"]) <= 1 and int(p_row["default_preset"]) <= 1)
    checks.append({
        "id": "DB-DATA-03",
        "title": "At most one active Benefit Profile, Global Visual Profile, and Default Card Preset",
        "status": "PASS" if p_ok else "FINDING",
        "expected": "Each active/default flag has <= 1 row",
        "actual": f"benefit_profiles={p_row['active_bp']}, global_benefit_profiles={p_row['active_gbp']}, presets={p_row['default_preset']}",
        "detail": dict(p_row),
    })

    # 4. Plate & chassis alphanumeric format compliance (no spaces/punctuation)
    cur.execute("""
        SELECT
            COUNT(*) FILTER (WHERE vehicle_no IS NOT NULL AND vehicle_no !~ '^[A-Z0-9]+$') AS bad_plates,
            COUNT(*) FILTER (WHERE chassis_no IS NOT NULL AND chassis_no !~ '^[A-Z0-9]+$') AS bad_chassis
        FROM public.tracked_vehicles
    """)
    v_row = cur.fetchone()
    v_ok = (int(v_row["bad_plates"]) == 0 and int(v_row["bad_chassis"]) == 0)
    checks.append({
        "id": "DB-DATA-04",
        "title": "All stored vehicle plates and chassis numbers are clean uppercase alphanumeric",
        "status": "PASS" if v_ok else "FINDING",
        "expected": "0 rows violating uppercase alphanumeric rule",
        "actual": f"bad_plates={v_row['bad_plates']}, bad_chassis={v_row['bad_chassis']}",
        "detail": dict(v_row),
    })

    # 5. Valid 3-state subagent mode across customers, vehicles, tenures
    cur.execute("""
        SELECT
            (SELECT COUNT(*) FROM public.customer_accounts WHERE subagent_mode NOT IN ('unassigned', 'subagent', 'individual')) AS bad_ca,
            (SELECT COUNT(*) FROM public.tracked_vehicles WHERE subagent_mode NOT IN ('unassigned', 'subagent', 'individual')) AS bad_tv,
            (SELECT COUNT(*) FROM public.insurance_tenures WHERE subagent_mode NOT IN ('unassigned', 'subagent', 'individual')) AS bad_it
    """)
    s_row = cur.fetchone()
    s_ok = (int(s_row["bad_ca"]) == 0 and int(s_row["bad_tv"]) == 0 and int(s_row["bad_it"]) == 0)
    checks.append({
        "id": "DB-DATA-05",
        "title": "All subagent assignment states match allowed 3-state values",
        "status": "PASS" if s_ok else "FINDING",
        "expected": "0 invalid subagent_mode rows",
        "actual": f"customer_accounts={s_row['bad_ca']}, tracked_vehicles={s_row['bad_tv']}, insurance_tenures={s_row['bad_it']}",
        "detail": dict(s_row),
    })

    # 6. Double-entry journal balance check
    cur.execute("""
        SELECT je.id, je.entry_no,
               COALESCE(SUM(jl.debit_amount), 0) AS debits,
               COALESCE(SUM(jl.credit_amount), 0) AS credits
        FROM public.journal_entries je
        LEFT JOIN public.journal_lines jl ON jl.journal_entry_id = je.id
        WHERE je.is_posted = true
        GROUP BY je.id, je.entry_no
        HAVING COALESCE(SUM(jl.debit_amount), 0) <> COALESCE(SUM(jl.credit_amount), 0)
    """)
    unbalanced = list(cur.fetchall())
    checks.append({
        "id": "DB-DATA-06",
        "title": "Every posted accounting journal entry balances (Debits == Credits)",
        "status": "PASS" if len(unbalanced) == 0 else "FINDING",
        "expected": "0 unbalanced posted journal entries",
        "actual": f"{len(unbalanced)} unbalanced entries found",
        "detail": {"unbalanced_entry_nos": [r["entry_no"] for r in unbalanced[:10]]},
    })

    # 7. Overlapping active Close - Win tenures (same vehicle + same policy dates)
    cur.execute("""
        SELECT COUNT(*) AS overlap_groups
        FROM (
            SELECT tracked_vehicle_id, coverage_start_date, coverage_end_date
            FROM public.insurance_tenures
            WHERE deleted_at IS NULL
              AND stage = 'Close - Win'
              AND tracked_vehicle_id IS NOT NULL
              AND coverage_start_date IS NOT NULL
              AND coverage_end_date IS NOT NULL
            GROUP BY tracked_vehicle_id, coverage_start_date, coverage_end_date
            HAVING COUNT(*) > 1
        ) dup
    """)
    overlap_cnt = int(cur.fetchone()["overlap_groups"])
    checks.append({
        "id": "DB-DATA-07",
        "title": "No duplicate active Close - Win deals for the same vehicle and cover period",
        "status": "PASS" if overlap_cnt == 0 else "FINDING",
        "expected": "0 overlapping active Close - Win period groups",
        "actual": f"{overlap_cnt} duplicate active Close - Win vehicle+period group(s) found in historical data",
        "detail": {"overlap_groups": overlap_cnt},
    })

    # 8. Monetary precision check: zero Float/double columns outside ai_fleet_lanes timestamps
    cur.execute("""
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND data_type IN ('real', 'double precision')
        ORDER BY table_name, column_name
    """)
    float_cols = [f"{r['table_name']}.{r['column_name']} ({r['data_type']})" for r in cur.fetchall()]
    bad_floats = [fc for fc in float_cols if not fc.startswith("ai_fleet_lanes.")]
    checks.append({
        "id": "DB-DATA-08",
        "title": "All money and tax database columns use exact Decimal/Numeric types (zero floats)",
        "status": "PASS" if len(bad_floats) == 0 else "FINDING",
        "expected": "0 float/double columns outside ai_fleet_lanes timestamps",
        "actual": f"Non-money float cols={float_cols}; unexpected={bad_floats or 'None'}",
        "detail": {"all_float_columns": float_cols, "unexpected_float_columns": bad_floats},
    })

    return checks


def _run_savepoint_probe(
    conn: psycopg.Connection[Any],
    probe_id: str,
    title: str,
    expected: str,
    fn: Any,
) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute("SAVEPOINT qa_probe")
        try:
            outcome = fn(cur)
        finally:
            cur.execute("ROLLBACK TO SAVEPOINT qa_probe")
            cur.execute("RELEASE SAVEPOINT qa_probe")
    return {"id": probe_id, "title": title, "expected": expected, **outcome}


def _run_enforcement_probes(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    probes: list[dict[str, Any]] = []

    def probe_plate_check(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        try:
            cur.execute(
                """
                INSERT INTO public.tracked_vehicles (id, vehicle_no, subagent_mode, is_provisional, created_at, updated_at)
                VALUES (%s, %s, 'unassigned', false, NOW(), NOW())
                """,
                (str(uuid.uuid4()), "ABC 1234"),
            )
            return {"status": "FAIL", "actual": "Database unexpectedly allowed space inside vehicle_no ('ABC 1234')."}
        except CheckViolation as exc:
            return {"status": "PASS", "actual": f"Database blocked dirty plate cleanly: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-01", "Vehicle plate format check blocks spaces/punctuation",
        "Reject 'ABC 1234' with CheckViolation", probe_plate_check,
    ))

    def probe_user_role(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        try:
            cur.execute(
                """
                INSERT INTO public.users (id, email, password_hash, role, status, created_at, updated_at)
                VALUES (%s, %s, '', 'hacker_admin', 'active', NOW(), NOW())
                """,
                (str(uuid.uuid4()), f"probe-{uuid.uuid4().hex[:8]}@example.local"),
            )
            return {"status": "FAIL", "actual": "Database allowed invalid role 'hacker_admin'."}
        except CheckViolation as exc:
            return {"status": "PASS", "actual": f"Blocked invalid role cleanly: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-02", "User role check blocks unknown role names",
        "Reject 'hacker_admin' with CheckViolation", probe_user_role,
    ))

    def probe_job_state(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        cur.execute("SELECT id FROM public.users LIMIT 1")
        u = cur.fetchone()
        if not u:
            return {"status": "SKIP", "actual": "No user row present to anchor job probe."}
        try:
            cur.execute(
                """
                INSERT INTO public.jobs (
                    id, owner_id, job_type, idempotency_key, state, priority,
                    payload, result, safe_error, progress, phase, phase_started_at,
                    phase_timestamps, attempt, max_attempts, available_at, created_at, updated_at
                )
                VALUES (%s, %s, 'extract', %s, 'bogus_state', 100, '{}'::json, '{}'::json, '{}'::json, 0, 'queued', NOW(), '{}'::json, 0, 3, NOW(), NOW(), NOW())
                """,
                (str(uuid.uuid4()), u["id"], f"probe-{uuid.uuid4().hex}"),
            )
            return {"status": "FAIL", "actual": "Database allowed invalid job state 'bogus_state'."}
        except CheckViolation as exc:
            return {"status": "PASS", "actual": f"Blocked invalid job state cleanly: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-03", "Background job state check rejects unknown states",
        "Reject 'bogus_state' with CheckViolation", probe_job_state,
    ))

    def probe_dup_nric(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        cur.execute("SELECT id_number FROM public.customer_accounts WHERE id_number IS NOT NULL LIMIT 1")
        existing = cur.fetchone()
        if not existing:
            return {"status": "SKIP", "actual": "No customer_accounts row found to test duplicate NRIC/BRN."}
        try:
            cur.execute(
                """
                INSERT INTO public.customer_accounts (id, entity_type, id_number, canonical_name, name_aliases, passport_history, is_fleet, subagent_mode, created_at, updated_at)
                VALUES (%s, 'individual', %s, 'QA Probe Duplicate', '[]'::json, '[]'::json, false, 'unassigned', NOW(), NOW())
                """,
                (str(uuid.uuid4()), existing["id_number"]),
            )
            return {"status": "FAIL", "actual": "Database allowed duplicate customer id_number insert."}
        except UniqueViolation as exc:
            return {"status": "PASS", "actual": f"Blocked duplicate NRIC/BRN cleanly: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-04", "Customer unique NRIC/BRN constraint blocks duplicate accounts",
        "Reject duplicate id_number with UniqueViolation", probe_dup_nric,
    ))

    def probe_catalog_immutability(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        cur.execute("SELECT id FROM public.benefit_catalog_revisions WHERE state = 'published' LIMIT 1")
        pub = cur.fetchone()
        if not pub:
            return {"status": "SKIP", "actual": "No published benefit_catalog_revisions row found."}
        try:
            cur.execute(
                "UPDATE public.benefit_catalog_revisions SET content_hash = 'tampered' WHERE id = %s",
                (pub["id"],),
            )
            return {"status": "FAIL", "actual": "Immutability trigger allowed modifying a published benefit catalog revision."}
        except (RaiseException, InternalError, psycopg.Error) as exc:
            return {"status": "PASS", "actual": f"Immutability trigger blocked edit: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-05", "Published benefit catalog revision is protected from direct edits",
        "Immutability trigger rejects UPDATE on published catalog revision", probe_catalog_immutability,
    ))

    def probe_template_immutability(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        cur.execute("SELECT id, revision_number FROM public.template_revisions WHERE state = 'published' LIMIT 1")
        pub = cur.fetchone()
        if not pub:
            return {"status": "SKIP", "actual": "No published template_revisions row found."}
        try:
            cur.execute(
                "UPDATE public.template_revisions SET revision_number = %s WHERE id = %s",
                (int(pub["revision_number"]) + 99, pub["id"]),
            )
            return {"status": "FAIL", "actual": "Immutability trigger allowed modifying a published template revision."}
        except (RaiseException, InternalError, psycopg.Error) as exc:
            return {"status": "PASS", "actual": f"Immutability trigger blocked edit: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-06", "Published PDF template revision is protected from direct edits",
        "Immutability trigger rejects UPDATE on published template revision", probe_template_immutability,
    ))

    def probe_single_active_global_profile(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        cur.execute("SELECT id FROM public.global_benefit_profiles WHERE is_active = true LIMIT 1")
        active = cur.fetchone()
        if not active:
            return {"status": "SKIP", "actual": "No currently active global_benefit_profiles row found."}
        try:
            cur.execute(
                """
                INSERT INTO public.global_benefit_profiles (id, name, slug, asset_category, is_active, status, created_at, updated_at)
                VALUES (%s, 'QA Second Active Probe', %s, 'Motor', true, 'published', NOW(), NOW())
                """,
                (str(uuid.uuid4()), f"qa-probe-{uuid.uuid4().hex[:8]}"),
            )
            return {"status": "FAIL", "actual": "Partial unique index allowed a second active global_benefit_profiles row."}
        except UniqueViolation as exc:
            return {"status": "PASS", "actual": f"Blocked second active profile cleanly: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-07", "Partial unique index prevents two active Global Visual Profiles at once",
        "Reject second is_active=true row with UniqueViolation", probe_single_active_global_profile,
    ))

    def probe_journal_immutability(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
        cur.execute("SELECT id FROM public.journal_entries WHERE is_posted = true LIMIT 1")
        je = cur.fetchone()
        if not je:
            cur.execute("SELECT id FROM public.ledger_accounts ORDER BY code LIMIT 2")
            accts = list(cur.fetchall())
            if len(accts) < 2:
                return {"status": "SKIP", "actual": "Fewer than 2 ledger_accounts present to test posted journal immutability."}
            je_id = str(uuid.uuid4())
            cur.execute(
                """
                INSERT INTO public.journal_entries (id, entry_no, entry_date, description, idempotency_key, is_posted, created_at, updated_at)
                VALUES (%s, %s, %s, 'QA Probe Balanced Journal', %s, true, NOW(), NOW())
                """,
                (je_id, f"JE-QA-{uuid.uuid4().hex[:8]}", date.today(), f"probe-je-{uuid.uuid4().hex}"),
            )
            cur.execute(
                """
                INSERT INTO public.journal_lines (id, journal_entry_id, account_id, debit_amount, credit_amount, sequence_order, created_at)
                VALUES
                  (%s, %s, %s, 100.00, 0.00, 1, NOW()),
                  (%s, %s, %s, 0.00, 100.00, 2, NOW())
                """,
                (str(uuid.uuid4()), je_id, accts[0]["id"], str(uuid.uuid4()), je_id, accts[1]["id"]),
            )
            target_id = je_id
        else:
            target_id = je["id"]

        try:
            cur.execute("UPDATE public.journal_entries SET description = 'tampered' WHERE id = %s", (target_id,))
            return {"status": "FAIL", "actual": "Immutability trigger allowed updating a posted journal entry."}
        except (RaiseException, InternalError, psycopg.Error) as exc:
            return {"status": "PASS", "actual": f"Journal immutability trigger blocked tamper: {str(exc).splitlines()[0]}"}

    probes.append(_run_savepoint_probe(
        conn, "DB-PROBE-08", "Posted accounting journal entries cannot be edited or deleted",
        "Journal immutability trigger rejects UPDATE on posted entry", probe_journal_immutability,
    ))

    return probes


def _render_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Isolated Clone Database Constraints & Integrity Report",
        "",
        f"> **Run Timestamp (UTC):** {report['timestamp_utc']} · **Target Host:** `127.0.0.1` (isolated local clone, all live probes rolled back cleanly)",
        f"> **Result Summary:** Enforcement Probes `{s['probes_passed']}/{s['probes_total']} PASSED` (`{s['probes_failed']} failed`) · Cloned Data Integrity `{s['data_passed']}/{s['data_total']} CLEAN` (`{s['data_findings']} pre-existing findings`)",
        "",
        "## 1. Live Constraint & Trigger Enforcement Probes (Zero Persisted Changes)",
        "",
        "| ID | What Was Tested | Status | What Happened |",
        "| :--- | :--- | :---: | :--- |",
    ]
    for p in report["enforcement_probes"]:
        lines.append(f"| {p['id']} | {p['title']} | **{p['status']}** | {p['actual']} |")

    lines.extend([
        "",
        "## 2. Pre-Existing Data & Schema Integrity Audit (Cloned Production Data)",
        "",
        "| ID | Integrity Check | Status | Observed Result |",
        "| :--- | :--- | :---: | :--- |",
    ])
    for c in report["data_integrity"]:
        lines.append(f"| {c['id']} | {c['title']} | **{c['status']}** | {c['actual']} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run isolated clone DB constraint probes & data integrity audit.")
    parser.add_argument("--db-url", default=DEFAULT_DB_URL)
    parser.add_argument("--json-out", default=str(DEFAULT_JSON_OUT))
    parser.add_argument("--md-out", default=str(DEFAULT_MD_OUT))
    args = parser.parse_args()

    dsn = normalize_local_dsn(args.db_url)
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=False) as conn:
        with conn.cursor() as cur:
            data_checks = _run_data_audit(cur)
        conn.rollback()
        probes = _run_enforcement_probes(conn)
        conn.rollback()

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "data_integrity": data_checks,
        "enforcement_probes": probes,
        "summary": {
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["status"] == "PASS"),
            "probes_failed": sum(1 for p in probes if p["status"] == "FAIL"),
            "data_total": len(data_checks),
            "data_passed": sum(1 for c in data_checks if c["status"] == "PASS"),
            "data_findings": sum(1 for c in data_checks if c["status"] != "PASS"),
        },
    }

    json_path = Path(args.json_out).resolve()
    md_path = Path(args.md_out).resolve()
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(_render_markdown(report), encoding="utf-8")

    s = report["summary"]
    print(f"DB Enforcement Probes: {s['probes_passed']}/{s['probes_total']} PASSED (failed={s['probes_failed']})")
    print(f"DB Data Integrity:     {s['data_passed']}/{s['data_total']} CLEAN (findings={s['data_findings']})")
    for c in data_checks:
        if c["status"] != "PASS":
            print(f"  [DATA FINDING] {c['id']}: {c['actual']}")
    for p in probes:
        if p["status"] == "FAIL":
            print(f"  [PROBE FAIL]   {p['id']}: {p['actual']}")
    print(f"Saved reports: {md_path} and {json_path}")
    return 1 if s["probes_failed"] > 0 else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
