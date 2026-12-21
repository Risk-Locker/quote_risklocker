"""Single-task extraction worker backed by durable Postgres jobs."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from dateutil.relativedelta import relativedelta
from pathlib import Path

from app.services.vehicle_tracking_service import (
    is_valid_malaysian_plate,
    normalize_chassis_strict,
    normalize_engine_strict,
    normalize_plate,
    parse_date_safe,
)

from sqlalchemy import func, or_, select
from sqlalchemy.exc import DataError, IntegrityError, ProgrammingError

from app.core.errors import AIExtractionUnavailableException
from app.core.workspace import QC_TEMP_ROOT, REPOSITORY_ROOT, qc_temp_directory, resolve_qc_path
from app.domain.motor.quotation_validity import extract_issue_date_from_filename
from app.extraction.company_resolution import build_companies_payload, resolve_company
from app.extraction.db_lookups import get_db_packs, get_correction_memory
from app.extraction.pacer_sentinel import PacerSentinel, get_pacer_sentinel
from app.extraction.referred_case import (
    detect_referred_case_full_quote_hint,
    hydrate_referred_case_draft_from_ledger,
    is_referred_case_filename,
    resolve_referred_case_tenure_match,
)
from app.extraction.sandbox import extract_with_limits
from app.models.enums import AccountStatus, RecordStatus
from app.shared.text_utils import strip_nul_bytes
from app.services.token_preflight_service import estimate_pdf_tokens
from app.models.tables import (
    AppSetting,
    Batch,
    BenefitAlias,
    BenefitConcept,
    CompanyAlias,
    CustomerAccount,
    DraftSourceLineDecision,
    ExtractionBenefitLine,
    ExtractionRecord,
    FieldAlias,
    InsuranceCompany,
    InsuranceTenure,
    Job,
    QuotationDraft,
    Session,
    TrackedVehicle,
    UploadedFile,
    VehicleBrand,
    VehicleModel,
    new_id,
)
from app.services.job_service import claim_next_job, complete_job, fail_job, heartbeat_job, requeue_job_for_quota
from app.services.catalog_review_service import auto_apply_extracted_benefits
from app.storage.supabase import SupabaseStorage
from app.workers.render_worker import JobProcessingError as RenderJobProcessingError, process_render_job


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobProcessingError(RuntimeError):
    code: str
    safe_message: str

    def __str__(self) -> str:
        return self.safe_message


def _query_extraction_context(db) -> dict:
    aliases = {
        item.field_name: list(item.aliases or [])
        for item in db.scalars(select(FieldAlias).where(FieldAlias.status == AccountStatus.ACTIVE.value)).all()
    }
    brands: list[str] = []
    for item in db.scalars(select(VehicleBrand).where(VehicleBrand.status == AccountStatus.ACTIVE.value)).all():
        brands.extend([item.name, *(item.aliases or [])])
    models: list[str] = []
    for item in db.scalars(select(VehicleModel).where(VehicleModel.status == AccountStatus.ACTIVE.value)).all():
        models.extend([item.name, *(item.aliases or [])])

    company_rows = db.scalars(
        select(InsuranceCompany).where(InsuranceCompany.status == AccountStatus.ACTIVE.value)
    ).all()
    company_alias_rows = db.scalars(
        select(CompanyAlias).where(CompanyAlias.status == AccountStatus.ACTIVE.value)
    ).all()
    companies = build_companies_payload(company_rows, company_alias_rows)

    benefit_alias_rows = db.scalars(
        select(BenefitAlias).where(BenefitAlias.status == AccountStatus.ACTIVE.value)
    ).all()
    aliases_by_concept: dict[str, list[dict]] = {}
    for item in benefit_alias_rows:
        aliases_by_concept.setdefault(str(item.benefit_id), []).append({
            "phrase": item.phrase,
            "normalized_phrase": item.normalized_phrase,
            "scope": item.scope,
            "company_id": str(item.company_id) if item.company_id else None,
            "product_id": str(item.product_id) if item.product_id else None,
            "package_id": str(item.package_id) if item.package_id else None,
        })

    benefit_concepts = [
        {
            "concept_id": concept.id,
            "concept_key": concept.concept_key,
            "label": concept.label,
            "description": concept.description,
            "description_variants": concept.description_variants,
            "match_dataset": concept.match_dataset or [],
            "value_pattern_dataset": concept.value_pattern_dataset or [],
            "aliases": aliases_by_concept.get(str(concept.id), []),
        }
        for concept in db.scalars(
            select(BenefitConcept).where(BenefitConcept.status == AccountStatus.ACTIVE.value)
        ).all()
    ]
    return {
        "db_aliases": aliases,
        "db_brands": list(dict.fromkeys(brands)),
        "db_models": list(dict.fromkeys(models)),
        "db_companies": companies,
        "db_benefit_concepts": benefit_concepts,
        "db_packs": get_db_packs(db),
        "db_corrections": get_correction_memory(db, None),
    }


def load_extraction_context(db) -> dict:
    """Load immutable request inputs once before spawning the extractor with in-memory caching."""
    from app.core.cache import get_or_set
    return get_or_set("extraction_context", lambda: _query_extraction_context(db), ttl_seconds=120.0)


def _company_resolution(fields: dict, companies: list[dict]) -> dict:
    selected = str((fields.get("insurance_company") or {}).get("value") or "").strip()
    return resolve_company(selected, companies)


def _record_values(full: dict) -> dict:
    return strip_nul_bytes({
        "method_summary": full.get("method_summary") or [],
        "raw_text": full.get("raw_text") or "",
        "ocr_text": full.get("ocr_text") or "",
        "page_text": full.get("page_text") or [],
        "words": full.get("words") or [],
        "blocks": full.get("blocks") or [],
        "tables": full.get("tables") or [],
        "images": full.get("images") or [],
        "regions": full.get("regions") or [],
        "candidates": full.get("candidates") or {},
        "benefit_lines": full.get("benefit_lines") or [],
        "company_resolution": full.get("company_resolution") or {},
        "warnings": full.get("warnings") or [],
        "reading_quality": full.get("reading_quality") or "check_needed",
    })


def _release_db_before_blocking_io(db) -> None:
    """Release pooled DB connection before slow external HTTPS/Gemini extraction I/O.

    Leaves in-memory SQLite (:memory:) connections intact so transient test
    databases are never torn down mid-job.
    """
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    bind = None
    try:
        bind = db.get_bind()
    except Exception:
        bind = getattr(db, "bind", None)
    url = getattr(bind, "url", None)
    is_memory_sqlite = (
        url is not None
        and getattr(url, "drivername", "").startswith("sqlite")
        and (getattr(url, "database", None) in (None, "", ":memory:"))
    )
    if not is_memory_sqlite:
        close_fn = getattr(db, "close", None)
        if callable(close_fn):
            close_fn()


def process_extraction_job(
    db,
    settings,
    job: Job,
    *,
    worker_id: str,
    storage: SupabaseStorage | None = None,
    extractor=extract_with_limits,
    context_loader=load_extraction_context,
    pacer: PacerSentinel | None = None,
) -> None:
    """Process one already-leased extraction job and atomically complete it."""

    uploaded = db.get(UploadedFile, job.uploaded_file_id) if job.uploaded_file_id else None
    session = db.get(Session, job.session_id) if job.session_id else None
    if not uploaded or not session:
        raise JobProcessingError("source_missing", "The uploaded document is no longer available.")
    draft = db.get(QuotationDraft, session.draft_id)
    batch = db.get(Batch, uploaded.batch_id)
    if not draft or not batch:
        raise JobProcessingError("workspace_missing", "The quotation workspace is incomplete.")
    if draft.revision != 1 or draft.scalar_decisions:
        raise JobProcessingError("draft_changed", "This quotation changed before extraction completed. Start a fresh upload.")

    heartbeat_job(db, job, worker_id=worker_id, progress=5, phase="validating_source", lease_seconds=300)
    logger.info("Job %s: validating source document (file=%s, name=%s)", job.id, uploaded.id, uploaded.original_filename)
    _job_started_perf = time.perf_counter()
    pipeline_trace: list[dict] = []

    def _trace(progress: int, stage: str, message: str, detail: dict | None = None, ts: str | None = None) -> None:
        entry: dict = {
            "ts": ts or datetime.now(timezone.utc).isoformat(),
            "progress": progress,
            "stage": stage,
            "message": message,
        }
        if detail:
            entry["detail"] = detail
        pipeline_trace.append(entry)

    _trace(
        0,
        "staged",
        f"Staged PDF '{uploaded.original_filename}' queued for worker '{worker_id}' (attempt {job.attempt}/{job.max_attempts}).",
        {"job_id": str(job.id), "filename": uploaded.original_filename, "attempt": job.attempt},
        ts=job.created_at.isoformat() if getattr(job, "created_at", None) else None,
    )
    source_bytes = (storage or SupabaseStorage(settings)).download_bytes(uploaded.storage_path)

    expected_hash = uploaded.storage_sha256 or ""
    if not expected_hash or not hashlib.sha256(source_bytes).hexdigest() == expected_hash:
        raise JobProcessingError("source_integrity_failed", "The uploaded document failed its integrity check.")
    maximum = getattr(settings, "max_source_pdf_bytes", None)
    if maximum and len(source_bytes) > maximum:
        raise JobProcessingError("source_limit_exceeded", "The uploaded document exceeds the configured source limit.")

    logger.info("Job %s: source document ready (%d bytes)", job.id, len(source_bytes))
    _trace(
        5,
        "source_validated",
        f"Source document verified ({len(source_bytes):,} bytes, SHA-256 OK, storage={uploaded.storage_provider}).",
        {"size_bytes": len(source_bytes), "storage_provider": uploaded.storage_provider},
    )

    if job.cancelled_at is not None or job.state == "cancelled":
        logger.info("Job %s was cancelled before extraction started; aborting.", job.id)
        return

    # Pre-flight token estimation to prevent quota overrun
    token_info = estimate_pdf_tokens(source_bytes, filename=uploaded.original_filename)
    estimated_tokens = token_info.get("estimated_tokens", 12_000)
    is_eligible = token_info.get("is_eligible", True)

    enhanced_reading = bool((job.payload or {}).get("enhanced_reading"))
    if not is_eligible and enhanced_reading:
        logger.warning(
            "Job %s: file %s exceeds safe 200k TPM quota (~%d tokens across %d pages); falling back to deterministic extraction",
            job.id,
            uploaded.original_filename,
            estimated_tokens,
            token_info.get("page_count", 0),
        )
        enhanced_reading = False

    # Count queued + active extract_pdf jobs so PacerSentinel switches to batch pacing (>20 staged)
    try:
        staged_count = int(
            db.scalar(
                select(func.count(Job.id)).where(
                    Job.job_type == "extract_pdf",
                    Job.state.in_(["queued", "processing"]),
                )
            )
            or 1
        )
    except Exception:
        staged_count = 1

    # Only run caller-provided PacerSentinel if explicitly injected (e.g. unit tests);
    # otherwise GeminiFleetGateway handles 2D lane pacing DB-free inside execute_gemini_request.
    slot_idx = 0
    pacing_delay = 0.0
    if pacer is not None:
        slot_idx, pacing_delay = pacer.acquire(
            estimated_tokens=estimated_tokens,
            staged_count=staged_count,
        )
        _trace(
            10,
            "preflight_and_pacing",
            f"Preflight ~{estimated_tokens:,} tokens across {token_info.get('page_count', 0)} page(s); PacerSentinel slot {slot_idx} applied {pacing_delay:.2f}s delay (staged_queue={staged_count}).",
            {
                "estimated_tokens": estimated_tokens,
                "page_count": token_info.get("page_count", 0),
                "staged_count": staged_count,
                "pacer_slot": slot_idx,
                "pacing_delay_s": round(pacing_delay, 2),
            },
        )
    else:
        _trace(
            10,
            "preflight_and_pacing",
            f"Preflight ~{estimated_tokens:,} tokens across {token_info.get('page_count', 0)} page(s); queued={staged_count}, priority={getattr(job, 'priority', 100)} (routed to GeminiFleetGateway).",
            {
                "estimated_tokens": estimated_tokens,
                "page_count": token_info.get("page_count", 0),
                "staged_count": staged_count,
                "priority": getattr(job, "priority", 100),
            },
        )

    # Check cancellation after pacing delay
    db.refresh(job)
    if job.cancelled_at is not None or job.state == "cancelled":
        logger.info("Job %s was cancelled during pacing; aborting.", job.id)
        return

    job_id = str(job.id)
    uploaded_id = str(uploaded.id)
    session_id = str(session.id)
    draft_id = str(draft.id)
    batch_id = str(batch.id)
    upload_run_id = str(getattr(job, "upload_run_id", None) or "") or None
    job_priority = int(getattr(job, "priority", 100) or 100)
    # Proof-First 1-pass for both single & batch uploads (escalates to sibling model + Referee only on discrepancy)
    enable_dual_consensus = False
    source_filename = str(uploaded.original_filename or "")
    _init_opts = dict(draft.display_options or {})
    _init_mode = str(_init_opts.get("upload_document_mode") or "").lower()
    if _init_mode == "ref" or _init_opts.get("is_referred_case") is True:
        explicit_ref_override: bool | None = True
    elif _init_mode in {"quotation", "covernote"} or _init_opts.get("is_referred_case") is False:
        explicit_ref_override = False
    else:
        explicit_ref_override = None

    context = context_loader(db)
    heartbeat_job(db, job, worker_id=worker_id, progress=15, phase="extracting", lease_seconds=300)
    logger.info("Job %s: executing extraction pipeline (enhanced_reading=%s, dual_consensus=%s)", job_id, enhanced_reading, enable_dual_consensus)
    _release_db_before_blocking_io(db)
    with qc_temp_directory("extract-") as directory:
        source_path = (directory / "source.pdf").resolve()
        source_path.write_bytes(source_bytes)
        result = extractor(
            source_path,
            enhanced_reading=enhanced_reading,
            source_filename=source_filename,
            fail_closed=True,
            enable_dual_model_consensus=enable_dual_consensus,
            job_id=job_id,
            upload_run_id=upload_run_id,
            priority=job_priority,
            is_ref_case_override=explicit_ref_override,
            **context,
        )

    # Re-acquire fresh ORM instances after releasing the pooled DB connection
    job = db.get(Job, job_id)
    uploaded = db.get(UploadedFile, uploaded_id)
    session = db.get(Session, session_id)
    draft = db.get(QuotationDraft, draft_id)
    batch = db.get(Batch, batch_id)
    if not job:
        raise JobProcessingError("job_missing", "The extraction job is no longer available.")
    if not uploaded or not session or not draft or not batch:
        raise JobProcessingError("workspace_missing", "The quotation workspace is incomplete.")
    if job.cancelled_at is not None or job.state == "cancelled":
        logger.info("Job %s was cancelled during extraction; discarding results.", job.id)
        return

    full = result.get("full_record") or {}
    draft_data = result.get("draft") or {}
    values = _record_values(full)
    _gemini_telemetry = list(full.get("gemini_telemetry") or [])
    for _gt in _gemini_telemetry:
        if _gt.get("is_success"):
            _trace(
                55,
                "gemini_ai_call",
                f"Gemini call succeeded on {_gt.get('model')} ({_gt.get('slot_id')}) in {_gt.get('latency_ms', 0)}ms — {_gt.get('total_tokens', 0):,} tokens.",
                _gt,
            )
        else:
            _trace(
                45,
                "gemini_ai_call",
                f"Gemini call returned HTTP {_gt.get('status_code')} on {_gt.get('model')} ({_gt.get('slot_id')}) in {_gt.get('latency_ms', 0)}ms: {_gt.get('error') or 'error'}",
                _gt,
            )
    _trace(
        80,
        "extraction_complete",
        f"Extraction finished ({len(draft_data.get('fields') or {})} fields, {len(values.get('benefit_lines') or [])} benefit lines, quality={values.get('reading_quality')}, methods={values.get('method_summary')}).",
        {
            "field_count": len(draft_data.get("fields") or {}),
            "benefit_line_count": len(values.get("benefit_lines") or []),
            "reading_quality": values.get("reading_quality"),
            "method_summary": values.get("method_summary"),
        },
    )
    heartbeat_job(db, job, worker_id=worker_id, progress=85, phase="saving_review", lease_seconds=300)
    logger.info("Job %s: extraction completed (%d fields), saving review records", job.id, len(draft_data.get("fields") or {}))
    if not values["company_resolution"]:
        values["company_resolution"] = _company_resolution(draft_data.get("fields") or {}, context.get("db_companies") or [])

    values = strip_nul_bytes(values)
    record = db.scalar(select(ExtractionRecord).where(ExtractionRecord.uploaded_file_id == uploaded.id))
    if record is None:
        record = ExtractionRecord(id=new_id(), uploaded_file_id=uploaded.id, **values)
        db.add(record)
        db.flush()
    else:
        for field, value in values.items():
            setattr(record, field, value)
        db.flush()

    fields = draft_data.get("fields") or {}
    for field in fields.values():
        if isinstance(field, dict) and field.get("value") not in (None, "") and field.get("status") != "check_needed":
            field["status"] = "ready"

    _draft_opts_init = dict(draft.display_options or {})
    _explicit_upload_mode = str(_draft_opts_init.get("upload_document_mode") or "").lower()
    if _explicit_upload_mode == "ref" or _draft_opts_init.get("is_referred_case") is True:
        is_ref_case = True
    elif _explicit_upload_mode in {"quotation", "covernote"} or _draft_opts_init.get("is_referred_case") is False:
        is_ref_case = False
    else:
        is_ref_case = is_referred_case_filename(uploaded.original_filename)
    from app.extraction.entity_classifier import is_commercial_heavy_vehicle
    _vtype_w = str((fields.get("vehicle_type") or {}).get("value") or "")
    _model_w = str((fields.get("car_model") or {}).get("value") or "")
    _vclass_w = str((fields.get("vehicle_class") or {}).get("value") or "")
    _cap_w = str((fields.get("engine_cc") or {}).get("value") or "")
    _raw_w = f"{values.get('raw_text', '')} {values.get('ocr_text', '')}"
    if not is_ref_case:
        _is_comm_w = is_commercial_heavy_vehicle(
            vehicle_type=_vtype_w,
            car_model=_model_w,
            vehicle_class=_vclass_w,
            capacity_str=_cap_w,
            raw_text=_raw_w,
        )
        if _is_comm_w:
            fields["include_road_tax"] = {"value": "false", "status": "ready", "message": ""}
            fields["include_runner_fee"] = {"value": "false", "status": "ready", "message": ""}
            fields["roadtax"] = {"value": "0.00", "status": "ready", "message": ""}
            fields["service_fee"] = {"value": "0.00", "status": "ready", "message": ""}
        else:
            from app.services.admin_service import get_runner_fee_default

            fields["service_fee"] = {
                "value": f"{get_runner_fee_default(db):.2f}",
                "status": "ready",
                "message": "",
            }

    # Configurable Third Party Only (TPO) Extra Premium Surcharge & MMIP Priority Lock
    cov_val = str((fields.get("coverage_type") or {}).get("value") or "").strip().lower()
    fn_val = str(uploaded.original_filename or "").lower()
    _has_mmip = bool(
        re.search(r"\b(?:mmip|malaysian?\s+motor\s+insurance\s+pool)\b", f"{fn_val} {_raw_w}".lower())
        or "mmip" in str((fields.get("insurance_company") or {}).get("value") or "").lower()
    )
    if _has_mmip:
        fields["insurance_company"] = {"value": "MMIP", "status": "ready", "message": ""}
        fields["coverage_type"] = {"value": "Third Party", "status": "ready", "message": ""}
        fields["coverage_amount"] = {"value": "0.00", "status": "ready", "message": ""}
        cov_val = "third party"
        mmip_res = resolve_company("MMIP", context.get("db_companies") or [])
        if mmip_res.get("status") == "matched":
            values["company_resolution"] = mmip_res
            record.company_resolution = mmip_res
    is_tpo = (
        cov_val in ("third party", "third party only", "third_party")
        or "mmip" in fn_val
        or _has_mmip
    )
    applied_tpo_surcharge = "0.00"
    pre_tpo_motor_premium = ""
    if is_tpo:
        if not cov_val or "third" not in cov_val:
            fields["coverage_type"] = {"value": "Third Party", "status": "ready", "message": ""}
        from decimal import Decimal
        from app.domain.motor.money import ZERO, q2, to_decimal

        tpo_setting = db.get(AppSetting, "tpo_extra_premium")
        surcharge = Decimal("100.00")
        if tpo_setting and isinstance(tpo_setting.value, dict):
            raw_amt = tpo_setting.value.get("amount")
            surcharge = to_decimal(raw_amt, Decimal("100.00")) if raw_amt is not None else Decimal("100.00")
        if surcharge > ZERO:
            premium_f = fields.get("premium")
            if isinstance(premium_f, dict) and premium_f.get("value"):
                curr_p = to_decimal(premium_f["value"], ZERO)
                if curr_p > ZERO:
                    pre_tpo_motor_premium = f"{q2(curr_p):.2f}"
                    applied_tpo_surcharge = f"{q2(surcharge):.2f}"
                    premium_f["value"] = f"{q2(curr_p + surcharge):.2f}"
                    fields["premium"] = premium_f
            tot_f = fields.get("total_amount")
            if isinstance(tot_f, dict) and tot_f.get("value"):
                curr_tot = to_decimal(tot_f["value"], ZERO)
                if curr_tot > ZERO:
                    if not pre_tpo_motor_premium:
                        pre_tpo_motor_premium = f"{q2(curr_tot):.2f}"
                    applied_tpo_surcharge = f"{q2(surcharge):.2f}"
                    tot_f["value"] = f"{q2(curr_tot + surcharge):.2f}"
                    fields["total_amount"] = tot_f

    # Strictly preserve internal system quotation reference (never overwrite from PDF)
    existing_qref = (draft.fields or {}).get("quotation_reference") or session.quotation_ref
    qref_val = existing_qref.get("value") if isinstance(existing_qref, dict) else existing_qref
    if getattr(session, "is_test", False):
        if not qref_val or not str(qref_val).startswith("TEST-RL"):
            now_kl = datetime.now(timezone(timedelta(hours=8)))
            qref_val = f"TEST-RL{now_kl:%y}{new_id()[:5].upper()}"
            session.quotation_ref = qref_val
    elif not qref_val or not str(qref_val).startswith("RL"):
        from app.services.quotation_reference_service import generate_quotation_reference
        qref_val = session.quotation_ref if session.quotation_ref and str(session.quotation_ref).startswith("RL") else generate_quotation_reference(db)
        session.quotation_ref = qref_val
    fields["quotation_reference"] = {"value": qref_val, "status": "ready", "message": ""}

    # Eye-1 Referee + Eye-2 Online Vehicle Grounding & Consistency Gate
    from app.extraction.vehicle_grounding_service import (
        finalize_catalog_and_3eye_gate,
        run_level2_grounding_gate,
    )
    raw_evidence = f"{values.get('raw_text', '')} {values.get('ocr_text', '')}"
    if is_ref_case:
        level2_grounding = {"source": "referred_case_ledger_lock"}
        referee_notices = []
    else:
        fields, level2_grounding, referee_notices = run_level2_grounding_gate(
            db=db,
            fields=fields,
            raw_text=raw_evidence,
        )

    draft.fields = strip_nul_bytes(fields)
    draft.warnings = strip_nul_bytes(list(draft_data.get("warnings") or []) + referee_notices)
    draft.status = draft_data.get("status") or RecordStatus.CHECK_NEEDED.value
    draft.scalar_decisions = {
        name: {
            "decision": "confirm",
            "decided_by": draft.owner_id,
            "decided_at": datetime.now(timezone.utc).isoformat(),
        }
        for name, field in fields.items()
        if isinstance(field, dict) and field.get("value") not in (None, "")
    }
    uploaded.status = draft.status
    ai_warns = [w for w in (draft_data.get("warnings") or []) if "AI Notice:" in w]
    if ai_warns:
        curr_opts = dict(draft.display_options or {})
        curr_opts["ai_warning"] = ai_warns[0]
        draft.display_options = curr_opts
    uploaded.simple_issue = (
        "Cannot Read" if draft.status == RecordStatus.CANNOT_READ.value
        else "Please check this value." if draft.status == RecordStatus.CHECK_NEEDED.value
        else None
    )
    batch.status = draft.status
    session.detected_company = str((draft.fields.get("insurance_company") or {}).get("value") or "") or None
    company_id = (values["company_resolution"] or {}).get("company_id")
    if not session.detected_company and company_id:
        comp_obj = db.get(InsuranceCompany, company_id)
        if comp_obj:
            session.detected_company = comp_obj.name
    elif not session.detected_company and uploaded.original_filename:
        # Match filename against company names/aliases using standardized resolver
        fn_clean = uploaded.original_filename.replace("_", " ").replace("-", " ")
        db_comps = context.get("db_companies") or []
        res = resolve_company(fn_clean, db_comps)
        if res.get("status") == "matched" and res.get("company_id"):
            session.detected_company = res.get("display_name")
            if not company_id:
                company_id = res.get("company_id")
        else:
            fn_lower = fn_clean.lower()
            for comp_dict in db_comps:
                c_name = str(comp_dict.get("name") or "").lower()
                c_aliases = [str(a).lower() for a in comp_dict.get("aliases") or []]
                if any(n and len(n) >= 3 and n in fn_lower for n in [c_name, *c_aliases]):
                    session.detected_company = comp_dict.get("name")
                    if not company_id:
                        company_id = comp_dict.get("company_id")
                    break

    if company_id:
        draft.company_id = company_id
        uploaded.insurance_company_id = company_id
    if is_ref_case and session.detected_company and isinstance(draft.fields, dict):
        cur_ic = str((draft.fields.get("insurance_company") or {}).get("value") or "").strip() if isinstance(draft.fields.get("insurance_company"), dict) else ""
        if not cur_ic:
            draft.fields["insurance_company"] = {"value": session.detected_company, "status": "ready", "message": ""}

    from sqlalchemy.orm.attributes import flag_modified
    from app.extraction.candidate_finder import (
        is_blocked_vehicle_field_value,
        is_placeholder_customer_name,
    )
    from app.services.vehicle_tracking_service import (
        get_or_create_vehicle_tracking,
        is_valid_malaysian_plate,
    )

    def _fval(k: str) -> str:
        item = (draft.fields or {}).get(k)
        if isinstance(item, dict):
            val = item.get("value")
            return str(val).strip() if val is not None else ""
        return str(item).strip() if item is not None else ""

    fields_mutated = False
    if isinstance(draft.fields, dict):
        for cust_key in ("customer_name", "insured_name", "client_name"):
            cur_val = _fval(cust_key)
            if cur_val and is_placeholder_customer_name(cur_val) and cust_key in draft.fields:
                if isinstance(draft.fields[cust_key], dict):
                    draft.fields[cust_key] = {**draft.fields[cust_key], "value": ""}
                else:
                    draft.fields[cust_key] = ""
                fields_mutated = True
        for blocked_key in (
            "vehicle_no",
            "car_brand",
            "car_model",
            "chassis_no",
            "engine_no",
            "ic_or_brn",
            "customer_ic_no",
            "vehicle_year",
            "manufacture_year",
        ):
            cur_val = _fval(blocked_key)
            is_invalid = bool(cur_val) and (
                is_blocked_vehicle_field_value(cur_val)
                or (blocked_key == "engine_no" and normalize_engine_strict(cur_val) is None)
                or (blocked_key == "chassis_no" and normalize_chassis_strict(cur_val) is None)
            )
            if is_invalid and blocked_key in draft.fields:
                if isinstance(draft.fields[blocked_key], dict):
                    draft.fields[blocked_key] = {**draft.fields[blocked_key], "value": ""}
                else:
                    draft.fields[blocked_key] = ""
                fields_mutated = True
        if fields_mutated:
            flag_modified(draft, "fields")

    # Capture raw PDF plate & chassis BEFORE any in-tenure pre-hydration so Option 1 mismatch checks stay faithful
    from app.services.insurance_tenure_service import normalize_chassis as _norm_chassis_raw
    _pdf_raw_plate = normalize_plate(_fval("vehicle_no")) if _fval("vehicle_no") else ""
    _pdf_raw_chassis = _norm_chassis_raw(_fval("chassis_no")) if _fval("chassis_no") else ""

    # Early pre-hydration from anchored tenure BEFORE catalog seeding & benefit auto-apply
    if not bool(getattr(session, "is_test", False)) and getattr(session, "tenure_id", None) and isinstance(draft.fields, dict):
        pre_tenure = db.get(InsuranceTenure, session.tenure_id)
        if pre_tenure:
            pre_tv = db.get(TrackedVehicle, pre_tenure.tracked_vehicle_id) if pre_tenure.tracked_vehicle_id else None
            pre_cust = db.get(CustomerAccount, pre_tenure.customer_id) if pre_tenure.customer_id else None
            pre_mutated = False

            def _pre_fill(key: str, val: object, *, is_cust: bool = False) -> None:
                nonlocal pre_mutated
                if val is None:
                    return
                s_val = str(val).strip()
                if not s_val:
                    return
                if is_cust and is_placeholder_customer_name(s_val):
                    return
                if not is_cust and is_blocked_vehicle_field_value(s_val):
                    return
                cur_obj = draft.fields.get(key)
                cur_s = str(cur_obj.get("value") or "").strip() if isinstance(cur_obj, dict) else str(cur_obj or "").strip()
                if cur_s and not (is_placeholder_customer_name(cur_s) if is_cust else is_blocked_vehicle_field_value(cur_s)):
                    return
                draft.fields[key] = {"value": s_val, "status": "ready", "source": "vehicle_profile_autofill"}
                pre_mutated = True

            pre_cust_name = (pre_cust.canonical_name if pre_cust else None) or pre_tenure.customer_name
            _pre_fill("customer_name", pre_cust_name, is_cust=True)
            if pre_tv:
                if pre_tv.manufacture_year:
                    _pre_fill("vehicle_year", pre_tv.manufacture_year)
                    if "manufacture_year" in draft.fields:
                        _pre_fill("manufacture_year", pre_tv.manufacture_year)
                if pre_tv.vehicle_type:
                    cur_draft_vt = str((draft.fields.get("vehicle_type") or {}).get("value") or "").strip() if isinstance(draft.fields.get("vehicle_type"), dict) else ""
                    cur_draft_model = str((draft.fields.get("car_model") or {}).get("value") or "").strip() if isinstance(draft.fields.get("car_model"), dict) else ""
                    from app.extraction.entity_classifier import is_motorcycle_vehicle_info

                    pre_is_lorry = pre_tv.vehicle_type in {"Lorry", "Truck", "Commercial", "EVCommercial"}
                    new_is_moto = is_motorcycle_vehicle_info(vehicle_type=cur_draft_vt, car_model=cur_draft_model)
                    if not (pre_is_lorry and new_is_moto):
                        _pre_fill("vehicle_type", pre_tv.vehicle_type)
                if getattr(pre_tv, "ownership_type", None):
                    _pre_fill("client_type", pre_tv.ownership_type)
                if pre_tv.car_brand:
                    _pre_fill("car_brand", pre_tv.car_brand)
                if pre_tv.car_model:
                    _pre_fill("car_model", pre_tv.car_model)
                if is_valid_malaysian_plate(pre_tv.vehicle_no):
                    _pre_fill("vehicle_no", pre_tv.vehicle_no)
            if pre_mutated:
                flag_modified(draft, "fields")

    catalog_ctx, three_eye = finalize_catalog_and_3eye_gate(
        db=db,
        draft=draft,
        grounding=level2_grounding,
        raw_text=raw_evidence,
        record=record,
        company_resolution=values.get("company_resolution"),
    )
    _trace(
        90,
        "grounding_and_3eye",
        f"Resolved insurer='{session.detected_company or 'Unknown'}', vehicle_type='{(draft.fields.get('vehicle_type') or {}).get('value') if isinstance(draft.fields.get('vehicle_type'), dict) else ''}', grounding={level2_grounding.get('source', 'n/a')}, 3-eye={three_eye.get('status', 'n/a')}.",
        {
            "detected_company": session.detected_company,
            "grounding_source": level2_grounding.get("source"),
            "three_eye_status": three_eye.get("status"),
            "referee_notices": referee_notices,
        },
    )

    existing_line_ids = {
        item.line_id
        for item in db.scalars(
            select(ExtractionBenefitLine).where(ExtractionBenefitLine.extraction_record_id == record.id)
        ).all()
        if item.extraction_record_id == record.id
    }
    new_lines = []
    for source in values["benefit_lines"]:
        line_id = str(source.get("line_id") or "")
        if not line_id or line_id in existing_line_ids:
            continue
        line = ExtractionBenefitLine(
            id=new_id(),
            extraction_record_id=record.id,
            line_id=line_id,
            raw_label=str(source.get("raw_label") or ""),
            normalized_label=str(source.get("normalized_label") or source.get("raw_label") or "")[:500],
            page_number=source.get("page_number"),
            section=source.get("section"),
            source_scope=str(source.get("source_scope") or "unknown"),
            line_kind=str(source.get("line_kind") or "unknown"),
            inclusion_state=str(source.get("inclusion_state") or "unknown"),
            evidence=source.get("evidence") or {},
            candidate_mappings=source.get("candidate_mappings") or [],
            extracted_value=source.get("extracted_value"),
        )
        db.add(line)
        new_lines.append(line)
        existing_line_ids.add(line_id)

    if new_lines:
        db.flush()
        for line in new_lines:
            db.add(DraftSourceLineDecision(
                id=new_id(),
                draft_id=draft.id,
                source_line_id=line.id,
                disposition="unresolved",
            ))
        db.flush()

    auto_apply_extracted_benefits(db, draft)

    # -------------------------------------------------------------------------
    # Auto-Resolve Vehicle, Customer Account & Insurance Tenure for All Quotes
    # -------------------------------------------------------------------------
    from app.services.insurance_tenure_service import (
        compute_quotation_content_hash,
        evaluate_tenure_ingestion,
        is_valid_chassis,
        normalize_chassis,
        resolve_or_create_tenure,
    )
    from app.services.customer_account_service import resolve_or_create_customer

    raw_plate = _fval("vehicle_no")
    raw_chassis = _fval("chassis_no")
    raw_engine = _fval("engine_no")
    raw_cc = _fval("engine_cc")
    raw_brand = _fval("car_brand")
    raw_model = _fval("car_model")
    raw_yom = _fval("vehicle_year") or _fval("manufacture_year") or _fval("year_of_manufacture") or _fval("yom")
    veh_yom_val: int | None = None
    if raw_yom:
        m_yom = re.search(r"\b(19\d{2}|20\d{2})\b", raw_yom)
        if m_yom:
            try:
                veh_yom_val = int(m_yom.group(1))
            except Exception:
                pass
    raw_cust = _fval("customer_name") or _fval("insured_name") or _fval("client_name")
    customer = "" if is_placeholder_customer_name(raw_cust) else raw_cust
    raw_id_cand = _fval("ic_or_brn") or _fval("customer_ic_no")
    raw_id = "" if is_blocked_vehicle_field_value(raw_id_cand) else raw_id_cand
    raw_new_brn_cand = _fval("new_brn")
    raw_new_brn = "" if is_blocked_vehicle_field_value(raw_new_brn_cand) else raw_new_brn_cand
    raw_old_brn_cand = _fval("old_brn")
    raw_old_brn = "" if is_blocked_vehicle_field_value(raw_old_brn_cand) else raw_old_brn_cand
    raw_nric_cand = _fval("nric_or_passport")
    raw_nric_or_passport = "" if is_blocked_vehicle_field_value(raw_nric_cand) else raw_nric_cand
    accounting_quarantine = next(
        (str(w) for w in (draft.warnings or []) if "Accounting Proof Gate:" in str(w)),
        None,
    )

    # Universal Tenure Dates Priority:
    # 1) PDF inside coverage period -> 2) filename date fallback -> 3) issue_date -> valid_until
    fn_date = extract_issue_date_from_filename(uploaded.original_filename)
    cover_start = (
        _fval("cover_start_date")
        or (fn_date.isoformat() if fn_date else "")
        or _fval("issue_date")
        or _fval("valid_until")
    )
    cover_end = _fval("cover_end_date") or _fval("valid_until")

    # Plate resolution priority:
    # 1) Valid PDF plate -> 2) Valid plate in filename -> 3) Explicit "N/A" (never substitute chassis/engine into plate)
    clean_plate = normalize_plate(raw_plate) if raw_plate else ""
    clean_chassis = normalize_chassis(raw_chassis) if (raw_chassis and not is_blocked_vehicle_field_value(raw_chassis)) else ""
    clean_engine = re.sub(r"[^A-Z0-9]", "", raw_engine.upper().strip()) if (raw_engine and not is_blocked_vehicle_field_value(raw_engine)) else ""

    if is_valid_malaysian_plate(clean_plate):
        effective_veh_no = clean_plate
    else:
        if uploaded.original_filename:
            clean_fn = uploaded.original_filename.upper().replace("_", " ").replace("-", " ")
            _special_fn_re = (
                r"\b(?:MALAYSIA|PUTRAJAYA|PATRIOT|PERFECT|CHANCELLOR|RIMAU|GOLD|EMADANI|MADANI|"
                r"MERDEKA|SARAWAK|NBOS|VIP|BAMBEE|SUKOM|WAWASAN|PETRA|LOTUS|SATRIA|TIARA|PERDANA|"
                r"JAGUH|KRISS|PROTON|PERODUA|NAZA|VISIT|G1M|1M4U|IM4U|T1M|K1M|M1M|NAAM|UNIMAS|"
                r"UNISZA|UNIMAP|IIUM|UIAM|UITM|USIM|UTEM|UTHM|UPSI|USM|UTM|UKM|UPM|UUM|UMS|UMP|"
                r"UMT|UMK|UPNM|MMU)\s*\d{1,4}\b"
            )
            fn_candidates = re.findall(_special_fn_re, clean_fn) + re.findall(r"\b[A-Z]{1,3}\s*\d{1,4}\s*[A-Z]?\b", clean_fn)
            for fn_candidate in fn_candidates:
                compact_cand = re.sub(r"\s+", "", fn_candidate)
                if (
                    not re.fullmatch(
                        r"20\d{2}|19\d{2}|PDF\d*|REF\d*|STMB|AMGEN|QBE|PDS|QUOTATION|QUOTE|DRAFT|CT\d+|V\d+|P\d+|Q\d+|QT\d+|REV\d+|PAGE\d+|DOC\d+|IMG\d+",
                        compact_cand,
                    )
                    and not is_blocked_vehicle_field_value(compact_cand)
                    and is_valid_malaysian_plate(compact_cand)
                ):
                    clean_plate = compact_cand
                    if isinstance(draft.fields, dict):
                        draft.fields["vehicle_no"] = {"value": compact_cand, "status": "ready", "source": "filename"}
                        fields_mutated = True
                    break
        effective_veh_no = clean_plate if is_valid_malaysian_plate(clean_plate) else "N/A"
        if effective_veh_no == "N/A" and isinstance(draft.fields, dict):
            prev_vno = draft.fields.get("vehicle_no")
            if isinstance(prev_vno, dict):
                draft.fields["vehicle_no"] = {**prev_vno, "value": "N/A", "status": "ready", "message": ""}
            else:
                draft.fields["vehicle_no"] = {"value": "N/A", "status": "ready", "message": ""}
            fields_mutated = True

    # AI Vehicle Brand & Model 2-Step Standardization (DB cache -> Gemini Fleet Gateway -> clean fallback)
    from app.services.vehicle_simplifier_service import combine_brand_and_model, simplify_vehicle_name_with_ai
    if is_ref_case:
        simp_brand, simp_model, simp_combined = "", "", ""
        effective_brand = raw_brand or None
        effective_model = raw_model or None
    else:
        _cand_clean_list = (values.get("candidates") or {}).get("clean_vehicle_name") or []
        _gemini_clean_name = (
            str(_cand_clean_list[0].get("value") or "").strip()
            if _cand_clean_list and isinstance(_cand_clean_list[0], dict)
            else ""
        )
        simp_brand, simp_model, simp_combined = simplify_vehicle_name_with_ai(
            raw_brand,
            raw_model,
            gemini_clean_name=_gemini_clean_name or None,
            allow_live_ai=True,
            db=db,
            job_id=job_id,
            upload_run_id=upload_run_id,
            filename=source_filename,
        )
        effective_brand = simp_brand or raw_brand or None
        effective_model = simp_combined or simp_model or raw_model or None
    if effective_brand and is_blocked_vehicle_field_value(effective_brand):
        effective_brand = None
    if effective_model and is_blocked_vehicle_field_value(effective_model):
        effective_model = None

    # Update draft fields with simplified human-readable vehicle name
    if isinstance(draft.fields, dict):
        if effective_brand:
            if "car_brand" in draft.fields and isinstance(draft.fields["car_brand"], dict):
                draft.fields["car_brand"]["value"] = effective_brand
            else:
                draft.fields["car_brand"] = {"value": effective_brand, "status": "ready", "message": ""}
            fields_mutated = True
        if effective_model:
            if "car_model" in draft.fields and isinstance(draft.fields["car_model"], dict):
                draft.fields["car_model"]["value"] = effective_model
            else:
                draft.fields["car_model"] = {"value": effective_model, "status": "ready", "message": ""}
            fields_mutated = True
        if simp_combined and "vehicle_model" in draft.fields:
            if isinstance(draft.fields["vehicle_model"], dict):
                draft.fields["vehicle_model"]["value"] = simp_combined
            else:
                draft.fields.pop("vehicle_model", None)
            fields_mutated = True
        if fields_mutated:
            flag_modified(draft, "fields")

    parsed_s_start = parse_date_safe(cover_start) if cover_start else None
    parsed_s_end = parse_date_safe(cover_end) if cover_end else None
    if parsed_s_start and parsed_s_start.tzinfo is None:
        parsed_s_start = parsed_s_start.replace(tzinfo=timezone.utc)
    if parsed_s_end and parsed_s_end.tzinfo is None:
        parsed_s_end = parsed_s_end.replace(tzinfo=timezone.utc)
    elif parsed_s_start:
        parsed_s_end = (parsed_s_start + relativedelta(years=1) - timedelta(days=1)).replace(tzinfo=timezone.utc)

    content_hash = compute_quotation_content_hash(
        fields=draft.fields,
        benefits=draft_data.get("benefits"),
    )
    session.content_hash = content_hash

    raw_doc_text = str(full.get("raw_text") or full.get("ocr_text") or "")
    doc_page_count = len(full.get("page_text") or [])
    from app.extraction.candidate_finder import classify_document_type
    curr_opts = dict(draft.display_options or {})
    resolved_doc_type, doc_type_meta = classify_document_type(
        text=raw_doc_text,
        filename=uploaded.original_filename,
        page_count=doc_page_count,
        gemini_doc_type=full.get("gemini_document_type"),
        existing_doc_type=session.document_type,
        manual_override=curr_opts.get("document_type_manual_override"),
    )
    is_cn = resolved_doc_type == "covernote"
    record.company_resolution = {
        **(record.company_resolution or {}),
        "document_type_classification": doc_type_meta,
    }
    _trace(
        88,
        "classify_document_type",
        f"Classified document as {resolved_doc_type} ({doc_type_meta.get('source')}, uncertain={bool(doc_type_meta.get('uncertain'))}).",
        doc_type_meta,
    )
    if doc_type_meta.get("uncertain"):
        logger.warning(
            "Uncertain document classification for session %s (%s): %s",
            session.id,
            uploaded.original_filename,
            doc_type_meta,
        )
        curr_opts["document_type_uncertain"] = True
    else:
        curr_opts.pop("document_type_uncertain", None)
    if is_ref_case:
        curr_opts["is_referred_case"] = True
        if detect_referred_case_full_quote_hint(raw_text=raw_doc_text):
            curr_opts["ref_full_quote_hint"] = True
        else:
            curr_opts.pop("ref_full_quote_hint", None)
    elif str((fields.get("include_road_tax") or {}).get("value") or "").lower() == "false" or is_commercial_heavy_vehicle(
        vehicle_type=str((fields.get("vehicle_type") or {}).get("value") or ""),
        car_model=effective_model,
        capacity_str=str((fields.get("engine_cc") or {}).get("value") or ""),
        raw_text=raw_doc_text,
    ):
        curr_opts.setdefault("include_road_tax", False)
        curr_opts.setdefault("include_runner_fee", False)
    is_sandbox_test = bool(getattr(session, "is_test", False))
    replaced_session_ids: list[str] = []

    if is_sandbox_test:
        # Strict Sandbox Firewall: Never write test sessions into live CustomerAccount, TrackedVehicle, or InsuranceTenure
        session.customer_id = None
        session.tracked_vehicle_id = None
        session.tenure_id = None
        if parsed_s_start:
            session.coverage_start_date = parsed_s_start
            session.coverage_end_date = parsed_s_end
        session.document_type = "covernote" if is_cn else "quotation"
        curr_opts["document_type"] = session.document_type
        curr_opts["is_sandbox"] = True
        draft.display_options = curr_opts
        tenure_id_out = None
    else:
        def _autofill_draft_field(key: str, value: object, *, is_cust: bool = False) -> bool:
            if value is None or not isinstance(draft.fields, dict):
                return False
            str_val = str(value).strip()
            if not str_val:
                return False
            if is_cust and is_placeholder_customer_name(str_val):
                return False
            if not is_cust and is_blocked_vehicle_field_value(str_val):
                return False
            existing = draft.fields.get(key)
            existing_val = (
                str(existing.get("value") or "").strip()
                if isinstance(existing, dict)
                else str(existing or "").strip()
            )
            if existing_val and not (is_placeholder_customer_name(existing_val) if is_cust else is_blocked_vehicle_field_value(existing_val)):
                return False
            draft.fields[key] = {
                "value": str_val,
                "status": "ready",
                "source": "vehicle_profile_autofill",
            }
            return True

        # Check if this upload is anchored inside an existing InsuranceTenure FIRST
        anchored_tenure = db.get(InsuranceTenure, session.tenure_id) if session.tenure_id else None
        anchored_veh = (
            db.get(TrackedVehicle, anchored_tenure.tracked_vehicle_id)
            if (anchored_tenure and anchored_tenure.tracked_vehicle_id)
            else None
        )
        cust_account: CustomerAccount | None = None
        veh: TrackedVehicle | None = None
        owner_alert: dict[str, Any] | None = None
        has_ledger_mismatch = False
        ai_hold_findings_pending: list[Any] = []
        ai_hold_summary: str | None = None
        ai_hold_snapshot: dict[str, Any] = {}
        pre_veh: TrackedVehicle | None = None
        pre_tenure: InsuranceTenure | None = None
        pre_tenure_cust: CustomerAccount | None = None
        hold_conflict_cust_id: str | None = None
        ref_matched_tenure: InsuranceTenure | None = None
        ref_match_reason: str | None = None
        ref_candidate_tenure_ids: list[str] = []
        ref_detected_plate: str | None = None
        # fn_date already resolved from uploaded filename above

        from app.extraction import gemini_extractor as _ge
        from app.services.ai_verification_gate_service import (
            persist_verification_findings,
            run_multimodal_pre_ledger_verification,
        )
        from app.services.customer_account_service import (
            find_customer_by_government_ids,
            find_customers_by_match_key,
            is_complementary_ssm_pair,
        )
        from app.services.gemini_account_service import GeminiAccountManager as _GAM
        from app.services.identity_normalization_service import (
            extract_dual_government_ids,
            normalize_canonical_name,
            normalize_match_key,
        )

        _allow_live_gate = bool(
            not is_ref_case
            and isinstance(_ge.get_key_pool(), _GAM)
            and _ge.get_key_pool().get_all_keys()
            and not hasattr(_ge.extract_with_gemini_sync, "assert_called")
            and not hasattr(extractor, "assert_called")
        )
        _gate_extracted_payload = {
            "customer_name": customer,
            "ic_or_brn": raw_id,
            "new_brn": raw_new_brn,
            "old_brn": raw_old_brn,
            "nric_or_passport": raw_nric_or_passport,
            "vehicle_no": clean_plate or effective_veh_no,
            "chassis_no": clean_chassis,
            "insurance_company": session.detected_company,
            "coverage_type": _fval("coverage_type"),
            "coverage_amount": _fval("coverage_amount"),
            "basic_premium": _fval("basic_premium"),
            "ncd_percent": _fval("ncd_percent"),
            "gross_premium": _fval("gross_premium"),
            "motor_premium": _fval("premium") or _fval("motor_premium") or _fval("premium_due"),
            "pdf_motor_premium": pre_tpo_motor_premium or (_fval("premium") or _fval("motor_premium") or _fval("premium_due")),
            "tpo_extra_premium": applied_tpo_surcharge,
            "roadtax": _fval("roadtax"),
            "service_fee": _fval("service_fee"),
            "total_amount": _fval("total_amount"),
        }

        def _collect_customer_candidates(extra_cust: CustomerAccount | None = None) -> list[CustomerAccount]:
            cands: list[CustomerAccount] = []
            seen_ids: set[str] = set()
            if extra_cust is not None:
                cands.append(extra_cust)
                seen_ids.add(extra_cust.id)
            parsed_ids = extract_dual_government_ids(
                raw_id,
                new_brn=raw_new_brn or None,
                old_brn=raw_old_brn or None,
                nric_or_passport=raw_nric_or_passport or None,
                customer_name=customer or None,
            )
            id_tokens = [
                tok
                for tok in (parsed_ids["new_brn"], parsed_ids["primary_id"], parsed_ids["old_brn"])
                if tok and not str(tok).upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
            ]
            if id_tokens:
                matched_by_id = list(
                    db.scalars(
                        select(CustomerAccount).where(
                            or_(
                                func.upper(CustomerAccount.id_number).in_(id_tokens),
                                func.upper(CustomerAccount.new_brn).in_(id_tokens),
                                func.upper(CustomerAccount.old_brn).in_(id_tokens),
                            )
                        )
                    ).all()
                )
                for row in matched_by_id:
                    if row.id not in seen_ids:
                        cands.append(row)
                        seen_ids.add(row.id)
            if customer:
                for row in find_customers_by_match_key(db, customer):
                    if row.id not in seen_ids:
                        cands.append(row)
                        seen_ids.add(row.id)
            return cands

        if anchored_tenure is not None and anchored_veh is not None:
            veh = anchored_veh
            session.tracked_vehicle_id = veh.id
            if anchored_tenure.customer_id:
                cust_account = db.get(CustomerAccount, anchored_tenure.customer_id)
            if cust_account is None and veh.customer_id:
                cust_account = db.get(CustomerAccount, veh.customer_id)

            if is_ref_case:
                ref_matched_tenure = anchored_tenure
                curr_opts.pop("ledger_plate_mismatch", None)
                if cust_account:
                    session.customer_id = cust_account.id
            else:
                # Option 1 Mismatch Guard: detect Plate, Chassis, BRN/IC, Customer Name, or Vehicle Brand mismatches
                from app.services.identity_normalization_service import normalize_government_id

                mismatched_fields: list[dict[str, str]] = []
                veh_real_plate = normalize_plate(veh.vehicle_no) if is_valid_malaysian_plate(veh.vehicle_no) else ""
                veh_real_chassis = normalize_chassis_strict(veh.chassis_no)
                pdf_real_plate = normalize_plate(_pdf_raw_plate) if is_valid_malaysian_plate(_pdf_raw_plate) else ""
                pdf_real_chassis = normalize_chassis_strict(_pdf_raw_chassis)
                if veh_real_plate and pdf_real_plate and pdf_real_plate != veh_real_plate:
                    mismatched_fields.append({"field": "Plate No", "extracted": pdf_real_plate, "ledger": veh_real_plate})
                if veh_real_chassis and pdf_real_chassis and pdf_real_chassis != veh_real_chassis:
                    mismatched_fields.append({"field": "Chassis / VIN", "extracted": pdf_real_chassis, "ledger": veh_real_chassis})

                from app.services.customer_account_service import is_same_ssm_brn_pair

                led_ic_raw = str(getattr(cust_account, "id_number", None) or "").strip() if cust_account else ""
                led_cust_name_for_id = (
                    (cust_account.canonical_name if cust_account else None)
                    or anchored_tenure.customer_name
                    or ""
                ).strip()
                is_complementary_pair = bool(
                    cust_account
                    and customer
                    and normalize_match_key(customer) == normalize_match_key(led_cust_name_for_id)
                    and is_complementary_ssm_pair(
                        cust_account,
                        new_brn=raw_new_brn or None,
                        old_brn=raw_old_brn or None,
                        raw_id=raw_id or None,
                        customer_name=customer or None,
                    )
                )
                if raw_id and led_ic_raw and not led_ic_raw.upper().startswith(("AUTO-", "TEMP-", "PENDING-")) and not is_complementary_pair:
                    ext_id_norm, ext_id_t = normalize_government_id(raw_id, customer_name=customer or None)
                    led_id_norm, led_id_t = normalize_government_id(led_ic_raw, customer_name=getattr(cust_account, "canonical_name", None))
                    if (
                        ext_id_t in {"nric", "brn_new", "brn_old", "passport"}
                        and led_id_t in {"nric", "brn_new", "brn_old", "passport"}
                        and ext_id_norm != led_id_norm
                        and not is_same_ssm_brn_pair(ext_id_norm, led_id_norm)
                    ):
                        mismatched_fields.append({"field": "IC / BRN", "extracted": ext_id_norm, "ledger": led_id_norm})

                led_cust_name = (
                    (cust_account.canonical_name if cust_account else None)
                    or anchored_tenure.customer_name
                    or ""
                ).strip()
                if customer and led_cust_name and not is_placeholder_customer_name(led_cust_name):
                    _stop_words = {"SDN", "BHD", "BERHAD", "ENTERPRISE", "TRADING", "PLT", "LTD", "CORP", "BIN", "BINTI"}
                    ext_tokens = {w for w in re.findall(r"[A-Z0-9]{3,}", customer.upper()) if w not in _stop_words}
                    led_tokens = {w for w in re.findall(r"[A-Z0-9]{3,}", led_cust_name.upper()) if w not in _stop_words}
                    if ext_tokens and led_tokens and not (ext_tokens & led_tokens):
                        mismatched_fields.append({"field": "Customer Name", "extracted": customer, "ledger": led_cust_name})

                def _norm_brand_family(val: str) -> str:
                    compact = normalize_plate(val)
                    if compact.startswith("MERCEDES"):
                        return "MERCEDES"
                    return compact

                led_brand = str(veh.car_brand or "").strip()
                if (
                    effective_brand
                    and led_brand
                    and not is_blocked_vehicle_field_value(effective_brand)
                    and not is_blocked_vehicle_field_value(led_brand)
                ):
                    norm_eb = _norm_brand_family(effective_brand)
                    norm_lb = _norm_brand_family(led_brand)
                    if norm_eb and norm_lb and norm_eb != norm_lb and norm_eb not in norm_lb and norm_lb not in norm_eb:
                        mismatched_fields.append({
                            "field": "Vehicle Brand / Model",
                            "extracted": " ".join(p for p in (effective_brand, effective_model) if p),
                            "ledger": " ".join(p for p in (led_brand, veh.car_model) if p),
                        })

                cand_customers = _collect_customer_candidates(cust_account)
                gate_res = run_multimodal_pre_ledger_verification(
                    pdf_bytes=source_bytes,
                    source_filename=source_filename,
                    extracted=_gate_extracted_payload,
                    candidate_customers=cand_customers,
                    matched_vehicle=veh,
                    target_tenure=anchored_tenure,
                    target_tenure_customer=cust_account,
                    operative_pages=full.get("page_text") or [],
                    accounting_quarantine_reason=accounting_quarantine,
                    allow_live_ai=_allow_live_gate,
                    job_id=job_id,
                    upload_run_id=upload_run_id,
                )

                if mismatched_fields or gate_res.verdict == "HOLD_CONFLICT":
                    has_ledger_mismatch = True
                    if mismatched_fields:
                        curr_opts["ledger_plate_mismatch"] = {
                            "extracted_plate": pdf_real_plate or None,
                            "extracted_chassis": pdf_real_chassis or None,
                            "ledger_plate": veh_real_plate or anchored_tenure.vehicle_no,
                            "ledger_chassis": veh_real_chassis,
                            "filename": uploaded.original_filename,
                            "detected_company": session.detected_company,
                            "mismatched_fields": mismatched_fields,
                        }
                    if gate_res.findings:
                        ai_hold_findings_pending = gate_res.findings
                        ai_hold_summary = gate_res.reasoning
                        ai_hold_snapshot = gate_res.verified_snapshot
                        if gate_res.verdict == "HOLD_CONFLICT":
                            hold_conflict_cust_id = cust_account.id if cust_account else None
                            curr_opts["ai_verification_status"] = "hold"
                            curr_opts["ai_verification_summary"] = gate_res.reasoning[:300]
                            session.customer_id = None
                            cust_account = None
                    if cust_account and curr_opts.get("ai_verification_status") != "hold":
                        session.customer_id = cust_account.id
                else:
                    curr_opts.pop("ledger_plate_mismatch", None)
                    curr_opts["ai_verification_status"] = "verified"
                    curr_opts["ai_verified_at"] = datetime.now(timezone.utc).isoformat()
                    curr_opts["ai_verification_summary"] = gate_res.reasoning[:300]
                    curr_opts.pop("ai_verification_finding_ids", None)
                    _snap_new_brn = (gate_res.verified_snapshot or {}).get("verified_new_brn") if gate_res else None
                    _snap_old_brn = (gate_res.verified_snapshot or {}).get("verified_old_brn") if gate_res else None
                    _needs_cust_upgrade = bool(
                        cust_account is not None
                        and (raw_id or raw_new_brn or raw_old_brn or _snap_new_brn or raw_nric_or_passport)
                        and (
                            str(getattr(cust_account, "id_number", None) or "").strip().upper().startswith(("PENDING-", "AUTO-", "TEMP-"))
                            or not getattr(cust_account, "new_brn", None)
                            or not getattr(cust_account, "old_brn", None)
                            or (getattr(cust_account, "id_type", None) == "brn_old" and re.fullmatch(r"\d{12}", str(getattr(cust_account, "id_number", "") or "").strip()))
                        )
                    )
                    if (cust_account is None and (customer or raw_id or raw_new_brn or raw_old_brn or _snap_new_brn or raw_nric_or_passport)) or _needs_cust_upgrade:
                        upgraded_cust, _ = resolve_or_create_customer(
                            db=db,
                            raw_name=customer or (cust_account.canonical_name if cust_account else None),
                            raw_id=raw_id or None,
                            new_brn=raw_new_brn or _snap_new_brn or None,
                            old_brn=raw_old_brn or _snap_old_brn or None,
                            nric_or_passport=raw_nric_or_passport or None,
                            auto_upgrade_brn=True,
                        )
                        if upgraded_cust:
                            cust_account = upgraded_cust
                            anchored_tenure.customer_id = cust_account.id
                            if not anchored_tenure.customer_name or str(anchored_tenure.customer_name).strip().upper() == str(cust_account.canonical_name).strip().upper():
                                anchored_tenure.customer_name = cust_account.canonical_name
                            if not veh.customer_id or veh.customer_id != cust_account.id:
                                veh.customer_id = cust_account.id
                    _prom_new_brn = str(
                        raw_new_brn
                        or _snap_new_brn
                        or (getattr(cust_account, "new_brn", None) if cust_account else "")
                        or ""
                    ).strip()
                    if re.fullmatch(r"(?:19|20)\d{10}", _prom_new_brn):
                        _f_prom = dict(draft.fields or {})
                        _cur_ic = str((_f_prom.get("ic_or_brn") or {}).get("value") if isinstance(_f_prom.get("ic_or_brn"), dict) else (_f_prom.get("ic_or_brn") or "")).strip()
                        _cur_ic_compact = re.sub(r"[^A-Za-z0-9]", "", _cur_ic.upper())
                        _old_preserve = str(
                            raw_old_brn
                            or _snap_old_brn
                            or (getattr(cust_account, "old_brn", None) if cust_account else "")
                            or (_cur_ic if re.fullmatch(r"\d{5,9}[A-Z]", _cur_ic_compact) else "")
                        ).strip()
                        if _cur_ic_compact != _prom_new_brn:
                            _f_prom["ic_or_brn"] = {"value": _prom_new_brn, "status": "ready", "message": ""}
                            _f_prom["new_brn"] = {"value": _prom_new_brn, "status": "ready", "message": ""}
                            if _old_preserve:
                                _f_prom["old_brn"] = {"value": _old_preserve, "status": "ready", "message": ""}
                            draft.fields = _f_prom
                            fields = _f_prom
                            flag_modified(draft, "fields")
                        raw_id = _prom_new_brn
                        raw_new_brn = _prom_new_brn
                    if gate_res.findings:
                        ai_hold_findings_pending = gate_res.findings
                        ai_hold_snapshot = gate_res.verified_snapshot
                    if cust_account:
                        session.customer_id = cust_account.id
        elif is_ref_case:
            # Standalone Ref upload: find matching vehicle & ledger read-only without creating/mutating any vehicle or ledger
            norm_ref_plate = normalize_plate(clean_plate) if is_valid_malaysian_plate(clean_plate) else ""
            ref_detected_plate = norm_ref_plate or None
            if norm_ref_plate:
                veh = db.scalar(
                    select(TrackedVehicle).where(
                        func.upper(func.replace(TrackedVehicle.vehicle_no, " ", "")) == norm_ref_plate
                    )
                )
            ref_lookup_date = fn_date or (parsed_s_start.date() if parsed_s_start else None)
            ref_match = resolve_referred_case_tenure_match(
                db,
                tracked_vehicle_id=veh.id if veh else None,
                vehicle_no=norm_ref_plate or None,
                filename_date=ref_lookup_date,
            )
            ref_matched_tenure = ref_match["matched_tenure"]
            ref_match_reason = ref_match["reason"]
            ref_candidate_tenure_ids = list(ref_match["candidate_tenure_ids"] or [])
            if veh is None and ref_matched_tenure is not None and ref_matched_tenure.tracked_vehicle_id:
                veh = db.get(TrackedVehicle, ref_matched_tenure.tracked_vehicle_id)
            if ref_matched_tenure is not None and ref_matched_tenure.customer_id:
                cust_account = db.get(CustomerAccount, ref_matched_tenure.customer_id)
            if cust_account is None and veh is not None and veh.customer_id:
                cust_account = db.get(CustomerAccount, veh.customer_id)
            if cust_account:
                session.customer_id = cust_account.id
        else:
            # Standalone / batch upload: run Multimodal AI Pre-Ledger Verification Gate BEFORE creating/mutating records!
            if is_valid_malaysian_plate(clean_plate):
                pre_veh = db.scalar(
                    select(TrackedVehicle).where(
                        func.upper(func.replace(TrackedVehicle.vehicle_no, " ", "")) == normalize_plate(clean_plate)
                    )
                )
            if pre_veh is None and clean_chassis:
                strict_ch = normalize_chassis_strict(clean_chassis)
                if strict_ch:
                    pre_veh = db.scalar(select(TrackedVehicle).where(TrackedVehicle.chassis_no == strict_ch))

            pre_tenure: InsuranceTenure | None = None
            if pre_veh is not None:
                pre_tenure = db.scalar(
                    select(InsuranceTenure)
                    .where(
                        InsuranceTenure.tracked_vehicle_id == pre_veh.id,
                        InsuranceTenure.deleted_at.is_(None),
                    )
                    .order_by(InsuranceTenure.coverage_start_date.desc())
                )
            elif effective_veh_no != "N/A":
                pre_tenure = db.scalar(
                    select(InsuranceTenure)
                    .where(
                        func.upper(func.replace(InsuranceTenure.vehicle_no, " ", "")) == effective_veh_no,
                        InsuranceTenure.deleted_at.is_(None),
                    )
                    .order_by(InsuranceTenure.coverage_start_date.desc())
                )

            pre_tenure_cust: CustomerAccount | None = None
            if pre_tenure and pre_tenure.customer_id:
                pre_tenure_cust = db.get(CustomerAccount, pre_tenure.customer_id)
            elif pre_veh and pre_veh.customer_id:
                pre_tenure_cust = db.get(CustomerAccount, pre_veh.customer_id)

            cand_customers = _collect_customer_candidates(pre_tenure_cust)
            gate_res = run_multimodal_pre_ledger_verification(
                pdf_bytes=source_bytes,
                source_filename=source_filename,
                extracted=_gate_extracted_payload,
                candidate_customers=cand_customers,
                matched_vehicle=pre_veh,
                target_tenure=pre_tenure,
                target_tenure_customer=pre_tenure_cust,
                operative_pages=full.get("page_text") or [],
                accounting_quarantine_reason=accounting_quarantine,
                allow_live_ai=_allow_live_gate,
                job_id=job_id,
                upload_run_id=upload_run_id,
            )

            if gate_res.verdict == "HOLD_CONFLICT":
                # HARD STOP: keep draft.fields intact from PDF and never overwrite or join existing CustomerAccount/TrackedVehicle/Tenure!
                has_ledger_mismatch = True
                ai_hold_findings_pending = gate_res.findings
                ai_hold_summary = gate_res.reasoning
                ai_hold_snapshot = gate_res.verified_snapshot
                hold_conflict_cust_id = pre_tenure_cust.id if pre_tenure_cust is not None else None
                curr_opts["ai_verification_status"] = "hold"
                curr_opts["ai_verification_summary"] = gate_res.reasoning[:300]
                session.customer_id = None
                session.tracked_vehicle_id = None
            else:
                if customer or raw_id or raw_new_brn or raw_old_brn or raw_nric_or_passport:
                    snap_new = (gate_res.verified_snapshot or {}).get("verified_new_brn") if gate_res else None
                    snap_old = (gate_res.verified_snapshot or {}).get("verified_old_brn") if gate_res else None
                    cust_account, discrepancies = resolve_or_create_customer(
                        db=db,
                        raw_name=customer or None,
                        raw_id=raw_id or None,
                        new_brn=raw_new_brn or snap_new or None,
                        old_brn=raw_old_brn or snap_old or None,
                        nric_or_passport=raw_nric_or_passport or None,
                        auto_upgrade_brn=True,
                    )
                    blocking_disc = [d for d in discrepancies if d.get("severity") == "blocking"]
                    if blocking_disc:
                        has_ledger_mismatch = True
                        from app.services.ai_verification_gate_service import VerificationFindingPayload

                        ai_hold_findings_pending = [
                            VerificationFindingPayload(
                                conflict_type=str(d.get("conflict_type") or "brn_owner_collision"),
                                severity="blocking",
                                field=str(d.get("field") or "ic_or_brn"),
                                pdf_value=str(d.get("id_value") or ""),
                                extracted_value=str(d.get("detected") or ""),
                                db_value=str(d.get("current") or ""),
                                candidate_customer_id=d.get("matched_customer_id"),
                                summary=str(d.get("message") or "Customer identity collision."),
                            )
                            for d in blocking_disc
                        ]
                        ai_hold_summary = ai_hold_findings_pending[0].summary
                        ai_hold_snapshot = gate_res.verified_snapshot
                        curr_opts["ai_verification_status"] = "hold"
                        curr_opts["ai_verification_summary"] = ai_hold_summary[:300]
                        cust_account = None
                    elif cust_account:
                        session.customer_id = cust_account.id
                        _prom_sa_new = str(
                            raw_new_brn
                            or snap_new
                            or getattr(cust_account, "new_brn", None)
                            or ""
                        ).strip()
                        if re.fullmatch(r"(?:19|20)\d{10}", _prom_sa_new):
                            _f_sa = dict(draft.fields or {})
                            _cur_sa_ic = str((_f_sa.get("ic_or_brn") or {}).get("value") if isinstance(_f_sa.get("ic_or_brn"), dict) else (_f_sa.get("ic_or_brn") or "")).strip()
                            _cur_sa_compact = re.sub(r"[^A-Za-z0-9]", "", _cur_sa_ic.upper())
                            _old_sa_preserve = str(
                                raw_old_brn
                                or snap_old
                                or getattr(cust_account, "old_brn", None)
                                or (_cur_sa_ic if re.fullmatch(r"\d{5,9}[A-Z]", _cur_sa_compact) else "")
                            ).strip()
                            if _cur_sa_compact != _prom_sa_new:
                                _f_sa["ic_or_brn"] = {"value": _prom_sa_new, "status": "ready", "message": ""}
                                _f_sa["new_brn"] = {"value": _prom_sa_new, "status": "ready", "message": ""}
                                if _old_sa_preserve:
                                    _f_sa["old_brn"] = {"value": _old_sa_preserve, "status": "ready", "message": ""}
                                draft.fields = _f_sa
                                fields = _f_sa
                                flag_modified(draft, "fields")
                            raw_id = _prom_sa_new
                            raw_new_brn = _prom_sa_new
                        non_blocking_disc = [d for d in discrepancies if d.get("severity") not in ("blocking", "info")]
                        if non_blocking_disc:
                            curr_opts = draft.display_options or {}
                            curr_opts["customer_discrepancies"] = non_blocking_disc
                            draft.display_options = curr_opts

                if not has_ledger_mismatch:
                    curr_opts["ai_verification_status"] = "verified"
                    curr_opts["ai_verified_at"] = datetime.now(timezone.utc).isoformat()
                    curr_opts["ai_verification_summary"] = gate_res.reasoning[:300]
                    curr_opts.pop("ai_verification_finding_ids", None)
                    if gate_res.findings:
                        ai_hold_findings_pending = gate_res.findings
                        ai_hold_snapshot = gate_res.verified_snapshot
                    veh, owner_alert = get_or_create_vehicle_tracking(
                        db=db,
                        vehicle_no=clean_plate or None,
                        customer_name=customer or None,
                        validity_date=cover_end or cover_start or None,
                        session_id=session.id,
                        brand=effective_brand,
                        model=effective_model,
                        engine_cc=raw_cc or None,
                        chassis_no=clean_chassis or None,
                        engine_no=clean_engine or None,
                        customer_id=cust_account.id if cust_account else None,
                    )

        autofill_mutated = False
        if veh:
            session.tracked_vehicle_id = veh.id

            # Auto-hydrate missing customer from matched master vehicle / active ownership / anchored tenure
            if not customer and not raw_id:
                if not cust_account and veh.customer_id:
                    cust_account = db.get(CustomerAccount, veh.customer_id)
                if not cust_account and veh.current_owner and getattr(veh.current_owner, "customer_id", None):
                    cust_account = db.get(CustomerAccount, veh.current_owner.customer_id)
                hydrated_name = (
                    (cust_account.canonical_name if cust_account else None)
                    or veh.current_owner_name
                    or (anchored_tenure.customer_name if anchored_tenure else None)
                    or ""
                ).strip()
                if is_placeholder_customer_name(hydrated_name):
                    hydrated_name = ""
                hydrated_ic = (
                    cust_account.id_number
                    if (cust_account and getattr(cust_account, "id_number", None) and not str(cust_account.id_number).upper().startswith(("AUTO-", "TEMP-", "PENDING-")))
                    else None
                )
                if cust_account:
                    session.customer_id = cust_account.id
                if hydrated_name:
                    customer = hydrated_name
                    if _autofill_draft_field("customer_name", hydrated_name, is_cust=True):
                        autofill_mutated = True
                    if isinstance(draft.fields, dict) and "insured_name" in draft.fields:
                        if _autofill_draft_field("insured_name", hydrated_name, is_cust=True):
                            autofill_mutated = True
                if hydrated_ic:
                    raw_id = hydrated_ic
                    if _autofill_draft_field("ic_or_brn", hydrated_ic):
                        autofill_mutated = True

            # Auto-hydrate missing vehicle plate/specs from matched TrackedVehicle onto draft.fields (skip if mismatch)
            if not has_ledger_mismatch:
                if is_valid_malaysian_plate(veh.vehicle_no) and not is_valid_malaysian_plate(clean_plate):
                    effective_veh_no = veh.vehicle_no
                    clean_plate = normalize_plate(veh.vehicle_no)
                    if isinstance(draft.fields, dict):
                        draft.fields["vehicle_no"] = {
                            "value": veh.vehicle_no,
                            "status": "ready",
                            "source": "vehicle_profile_autofill",
                        }
                        autofill_mutated = True
                if veh.chassis_no and not clean_chassis:
                    clean_chassis = veh.chassis_no
                    if _autofill_draft_field("chassis_no", veh.chassis_no):
                        autofill_mutated = True
                if veh.engine_no and not clean_engine:
                    clean_engine = veh.engine_no
                    if _autofill_draft_field("engine_no", veh.engine_no):
                        autofill_mutated = True
                if veh.car_brand and not effective_brand:
                    effective_brand = veh.car_brand
                    if _autofill_draft_field("car_brand", veh.car_brand):
                        autofill_mutated = True
                if veh.car_model and not effective_model:
                    effective_model = veh.car_model
                    if _autofill_draft_field("car_model", veh.car_model):
                        autofill_mutated = True
                if effective_brand or effective_model:
                    combined_vm = combine_brand_and_model(effective_brand, effective_model)
                    if _autofill_draft_field("vehicle_model", combined_vm):
                        autofill_mutated = True
                if veh.engine_cc and not raw_cc:
                    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

                    if VehicleCapacityParser.is_plausible_for_vehicle(
                        veh.engine_cc,
                        vehicle_type=veh.vehicle_type,
                    ):
                        raw_cc = veh.engine_cc
                        if _autofill_draft_field("engine_cc", veh.engine_cc):
                            autofill_mutated = True
                if veh.manufacture_year and not veh_yom_val:
                    veh_yom_val = veh.manufacture_year
                    if _autofill_draft_field("vehicle_year", veh.manufacture_year):
                        autofill_mutated = True
                    if isinstance(draft.fields, dict) and "manufacture_year" in draft.fields:
                        if _autofill_draft_field("manufacture_year", veh.manufacture_year):
                            autofill_mutated = True
                if veh.vehicle_type:
                    if _autofill_draft_field("vehicle_type", veh.vehicle_type):
                        autofill_mutated = True
                if getattr(veh, "ownership_type", None):
                    if _autofill_draft_field("client_type", veh.ownership_type):
                        autofill_mutated = True

            if autofill_mutated:
                flag_modified(draft, "fields")

            # Reverse-enrich TrackedVehicle ONLY when no plate/chassis mismatch was detected and not a Ref case
            if not has_ledger_mismatch and not is_ref_case:
                if veh_yom_val and not veh.manufacture_year:
                    veh.manufacture_year = veh_yom_val
                if raw_cc:
                    from app.domain.motor.vehicle_capacity import VehicleCapacityParser

                    draft_vt_for_cc = str((fields.get("vehicle_type") or {}).get("value") or "").strip() if isinstance(fields, dict) else ""
                    eff_vt_for_cc = veh.vehicle_type or draft_vt_for_cc or None
                    raw_cc_ok = VehicleCapacityParser.is_plausible_for_vehicle(raw_cc, vehicle_type=eff_vt_for_cc)
                    veh_cc_ok = bool(veh.engine_cc) and VehicleCapacityParser.is_plausible_for_vehicle(
                        veh.engine_cc,
                        vehicle_type=eff_vt_for_cc,
                    )
                    if raw_cc_ok and (not veh.engine_cc or not veh_cc_ok):
                        veh.engine_cc = raw_cc
                strict_chassis = normalize_chassis_strict(clean_chassis)
                if strict_chassis and not normalize_chassis_strict(veh.chassis_no):
                    c_clash = db.scalar(
                        select(TrackedVehicle).where(TrackedVehicle.chassis_no == strict_chassis, TrackedVehicle.id != veh.id)
                    )
                    if not c_clash:
                        veh.chassis_no = strict_chassis
                strict_engine = normalize_engine_strict(clean_engine)
                if strict_engine and not normalize_engine_strict(veh.engine_no):
                    e_clash = db.scalar(
                        select(TrackedVehicle).where(TrackedVehicle.engine_no == strict_engine, TrackedVehicle.id != veh.id)
                    )
                    if not e_clash:
                        veh.engine_no = strict_engine
                elif veh.engine_no and (is_blocked_vehicle_field_value(veh.engine_no) or normalize_engine_strict(veh.engine_no) is None):
                    veh.engine_no = None
                if effective_brand and not is_blocked_vehicle_field_value(effective_brand) and not veh.car_brand:
                    veh.car_brand = effective_brand
                if effective_model and not is_blocked_vehicle_field_value(effective_model) and not veh.car_model:
                    veh.car_model = effective_model
                raw_vt = str((fields.get("vehicle_type") or {}).get("value") or "").strip() if isinstance(fields, dict) else ""
                if raw_vt and "综合" not in raw_vt and not veh.vehicle_type:
                    veh.vehicle_type = raw_vt
                raw_ct = str((fields.get("client_type") or {}).get("value") or "").strip() if isinstance(fields, dict) else ""
                if raw_ct and not getattr(veh, "ownership_type", None):
                    from app.extraction.entity_classifier import normalize_ownership_type
                    norm_own = normalize_ownership_type(raw_ct)
                    if norm_own:
                        veh.ownership_type = norm_own
            if owner_alert:
                curr_opts = draft.display_options or {}
                curr_opts["owner_change_alert"] = owner_alert
                draft.display_options = curr_opts

        # Insurance Tenure (or quarantine standalone unmatched Ref / blank UNPLATED uploads for manual assignment)
        tenure: InsuranceTenure | None = ref_matched_tenure
        if not tenure and session.tenure_id:
            tenure = db.get(InsuranceTenure, session.tenure_id)
            if tenure and not is_ref_case:
                if veh and not tenure.tracked_vehicle_id:
                    tenure.tracked_vehicle_id = veh.id
                if cust_account and not tenure.customer_id:
                    tenure.customer_id = cust_account.id

        quarantine_reason: str | None = None
        if has_ledger_mismatch and curr_opts.get("ai_verification_status") == "hold":
            quarantine_reason = "ai_verification_hold"
            session.customer_id = None
            session.tracked_vehicle_id = None
        elif not tenure:
            if is_ref_case:
                quarantine_reason = ref_match_reason if ref_match_reason in {"ref_multiple_tenures", "ref_no_matching_ledger", "ref_missing_date"} else "ref_no_matching_ledger"
            elif effective_veh_no == "N/A" and not clean_chassis and len(clean_engine) < 5 and not customer:
                quarantine_reason = "missing_vehicle_and_customer"
            elif parsed_s_start is None and not cover_start:
                quarantine_reason = "missing_coverage_period"

        if quarantine_reason is not None:
            session.tenure_id = None
            session.document_type = "covernote" if (is_cn and not is_ref_case) else "quotation"
            curr_opts["document_type"] = session.document_type
            curr_opts["needs_ledger_assignment"] = True
            curr_opts["unassigned_reason"] = quarantine_reason
            if ref_candidate_tenure_ids:
                curr_opts["candidate_tenure_ids"] = ref_candidate_tenure_ids
            else:
                curr_opts.pop("candidate_tenure_ids", None)
            if ref_detected_plate:
                curr_opts["detected_ref_plate"] = ref_detected_plate
            else:
                curr_opts.pop("detected_ref_plate", None)
            if is_ref_case:
                curr_opts["is_referred_case"] = True
            draft.display_options = dict(curr_opts)
            flag_modified(draft, "display_options")
            tenure_id_out = None
        else:
            curr_opts.pop("needs_ledger_assignment", None)
            curr_opts.pop("unassigned_reason", None)
            curr_opts.pop("candidate_tenure_ids", None)
            curr_opts.pop("detected_ref_plate", None)
            if not tenure:
                tenure = resolve_or_create_tenure(
                    db=db,
                    vehicle_no=effective_veh_no,
                    customer_name=customer or "Valued Client",
                    start_date=(fn_date.isoformat() if (is_ref_case and fn_date) else (cover_start or None)),
                    end_date=(None if is_ref_case else (cover_end or None)),
                    tracked_vehicle_id=veh.id if veh else None,
                    customer_id=cust_account.id if cust_account else None,
                    chassis_no=None if is_ref_case else (clean_chassis or None),
                    engine_no=None if is_ref_case else (clean_engine or None),
                    created_by_id=getattr(session, "created_by_id", None) or getattr(session, "owner_id", None),
                )

            session.tenure_id = tenure.id
            if not has_ledger_mismatch:
                canon_veh = veh or (db.get(TrackedVehicle, tenure.tracked_vehicle_id) if tenure.tracked_vehicle_id else None)
                canon_cust = (db.get(CustomerAccount, tenure.customer_id) if tenure.customer_id else None) or cust_account
                canon_cust_id_num = str(getattr(canon_cust, "id_number", None) or "").strip().upper() if canon_cust else ""
                if tenure.customer_id and canon_cust and canon_cust_id_num and not canon_cust_id_num.startswith(("PENDING-", "AUTO-", "TEMP-")):
                    session.customer_id = tenure.customer_id
                if isinstance(draft.fields, dict):
                    from app.services.tenure_identity_sync_service import apply_canonical_ledger_identity_to_fields

                    draft.fields = apply_canonical_ledger_identity_to_fields(
                        dict(draft.fields or {}),
                        tenure=tenure,
                        tv=canon_veh,
                        cust=canon_cust,
                        sync_plate=True,
                        overwrite_existing=True,
                    )
                    flag_modified(draft, "fields")
            if is_ref_case:
                session.coverage_start_date = tenure.coverage_start_date
                session.coverage_end_date = tenure.coverage_end_date
                hydrate_referred_case_draft_from_ledger(
                    draft,
                    tenure=tenure,
                    veh=veh or tenure.tracked_vehicle,
                    cust_account=cust_account or tenure.customer,
                )
                curr_opts = {**(draft.display_options or {}), **curr_opts, "is_referred_case": True}
                draft.display_options = curr_opts
                flag_modified(draft, "display_options")
            elif parsed_s_start:
                # Quotations store their own dates on the session without ever shifting an existing ledger backwards;
                # only Cover Note sealing (seal_tenure_with_covernote below) locks final ledger coverage dates.
                session.coverage_start_date = parsed_s_start
                session.coverage_end_date = parsed_s_end
            else:
                session.coverage_start_date = tenure.coverage_start_date
                session.coverage_end_date = tenure.coverage_end_date
            tenure.last_activity_at = datetime.now(timezone.utc)

            if not is_ref_case and tenure:
                from app.services.marketing_comparison.ncd_evaluator import sync_tenure_ncd_from_documents

                sync_tenure_ncd_from_documents(db, tenure)

            if is_cn and not is_ref_case:
                from app.services.insurance_tenure_service import seal_tenure_with_covernote

                cand_pno = str((draft.fields.get("policy_number") or {}).get("value") or "").strip()
                if not cand_pno:
                    cand_qno = str((draft.fields.get("quotation_no") or {}).get("value") or "").strip()
                    if cand_qno and any(ch in cand_qno for ch in ["/", "-", "."]):
                        cand_pno = cand_qno
                draft.display_options = curr_opts
                savepoint_ctx = db.begin_nested() if hasattr(db, "begin_nested") else contextlib.nullcontext()
                try:
                    with savepoint_ctx:
                        seal_tenure_with_covernote(
                            db=db,
                            tenure=tenure,
                            session=session,
                            user_id=getattr(session, "owner_id", None) or getattr(session, "created_by_id", None),
                            parsed_start=parsed_s_start,
                            parsed_end=parsed_s_end,
                            policy_number=cand_pno or None,
                            company_id=company_id,
                        )
                except Exception as exc:
                    logger.warning("Could not seal tenure %s with covernote (savepoint rolled back cleanly): %s", tenure.id, exc)
                    curr_opts = dict(curr_opts)
                    curr_opts["covernote_seal_warning"] = f"Covernote seal skipped ({type(exc).__name__})."
                    draft.display_options = curr_opts
                    flag_modified(draft, "display_options")
                curr_opts = dict(draft.display_options or {})
            else:
                session.document_type = "quotation"
                curr_opts["document_type"] = "quotation"
                curr_opts.pop("duplicate_detected", None)
                curr_opts.pop("original_session_id", None)
                curr_opts.pop("original_version", None)
                curr_opts.pop("new_version", None)
                curr_opts.pop("duplicate_message", None)
                curr_opts.pop("tenure_version_notice", None)

                # 2-slot permanent auto-replace per insurer inside this tenure:
                # 1 Quotation slot + 1 Ref slot per insurer (Cover Notes are never touched here).
                from app.services.trash_service import replace_superseded_slot_sessions

                effective_storage = storage
                if effective_storage is None:
                    try:
                        effective_storage = SupabaseStorage(settings)
                    except Exception:
                        effective_storage = None

                slot_replaced = replace_superseded_slot_sessions(
                    db,
                    tenure=tenure,
                    session=session,
                    is_ref_case=bool(is_ref_case),
                    storage=effective_storage,
                )
                if slot_replaced:
                    replaced_session_ids.extend(slot_replaced)
                    curr_opts["replaced_previous_slot"] = True

                session.tenure_version = 1
                session.is_tenure_active = True
                session.duplicate_of_session_id = None
                session.duplicate_resolution = None
            draft.display_options = dict(curr_opts)
            flag_modified(draft, "display_options")
            tenure_id_out = tenure.id

        if ai_hold_findings_pending:
            saved_ai_findings = persist_verification_findings(
                db,
                scope="upload_gate",
                findings=ai_hold_findings_pending,
                session_id=session.id,
                tenure_id=(anchored_tenure.id if anchored_tenure else (tenure.id if tenure else (pre_tenure.id if pre_tenure else None))),
                customer_id=(
                    cust_account.id
                    if cust_account
                    else (hold_conflict_cust_id or (pre_tenure_cust.id if pre_tenure_cust else (anchored_tenure.customer_id if anchored_tenure else (session.customer_id or None))))
                ),
                tracked_vehicle_id=(veh.id if veh else (pre_veh.id if pre_veh else (anchored_veh.id if anchored_veh else None))),
                verified_snapshot=ai_hold_snapshot,
            )
            if curr_opts.get("ai_verification_status") == "hold":
                curr_opts["ai_verification_finding_ids"] = [f.id for f in saved_ai_findings if f.status == "open"]
                draft.display_options = dict(curr_opts)
                flag_modified(draft, "display_options")
        _trace(
            95,
            "tenure_ingestion",
            (
                f"Quarantined upload ({quarantine_reason}) for manual ledger assignment."
                if quarantine_reason
                else f"Ingested as {session.document_type} v{getattr(session, 'tenure_version', 1)} into tenure {tenure_id_out} (duplicate={bool(curr_opts.get('duplicate_detected'))})."
            ),
            {
                "tenure_id": tenure_id_out,
                "document_type": session.document_type,
                "version": getattr(session, "tenure_version", 1),
                "duplicate_detected": bool(curr_opts.get("duplicate_detected")),
                "quarantine_reason": quarantine_reason,
            },
        )

    _total_ms = int((time.perf_counter() - _job_started_perf) * 1000)
    _trace(
        100,
        "completed",
        f"Pipeline completed in {_total_ms}ms (session={session.id}, draft={draft.id}, tenure={tenure_id_out}).",
        {"duration_ms": _total_ms, "session_id": session.id, "draft_id": draft.id, "tenure_id": tenure_id_out},
    )
    record.company_resolution = {**(record.company_resolution or {}), "pipeline_trace": pipeline_trace}

    complete_job(
        db,
        job,
        worker_id,
        {"session_id": session.id, "draft_id": draft.id, "tenure_id": tenure_id_out},
    )

    if getattr(job, "upload_run_id", None):
        try:
            from app.services.upload_run_service import sync_upload_run_status

            sync_upload_run_status(db, str(job.upload_run_id))
            db.commit()
        except Exception:
            pass

    if tenure_id_out:
        try:
            from app.services.marketing_comparison.materialize import materialize_comparison_entries

            materialize_comparison_entries(db, str(tenure_id_out), sync_session_ids={session.id})
            parent_t = db.get(InsuranceTenure, str(tenure_id_out))
            if (
                parent_t is not None
                and q2(parent_t.road_tax) > ZERO
                and parent_t.include_road_tax is not False
            ):
                child_renewals = list(
                    db.scalars(
                        select(InsuranceTenure).where(
                            InsuranceTenure.previous_tenure_id == parent_t.id,
                            InsuranceTenure.deleted_at.is_(None),
                            InsuranceTenure.is_discarded == False,
                        )
                    ).all()
                )
                child_updated = False
                for child_t in child_renewals:
                    if q2(child_t.road_tax) == ZERO and child_t.include_road_tax is not False:
                        has_child_entries = db.scalar(
                            select(TenureComparisonEntry.id)
                            .where(TenureComparisonEntry.tenure_id == child_t.id)
                            .limit(1)
                        )
                        if not has_child_entries:
                            child_t.road_tax = q2(parent_t.road_tax)
                            child_updated = True
                if child_updated:
                    db.commit()
        except Exception as _mat_exc:
            logger.warning("Post-extraction comparison materialization note for tenure %s: %s", tenure_id_out, _mat_exc)
        try:
            from app.models.tables import InsuranceTenure as _TenureTbl
            from app.services.quote_task_service import mark_tenure_quote_task_uploaded

            linked_tenure = db.get(_TenureTbl, str(tenure_id_out))
            if linked_tenure is not None:
                mark_tenure_quote_task_uploaded(db, linked_tenure, session)
                db.commit()
        except Exception as _qt_exc:
            logger.warning("Post-extraction quote task update note for tenure %s: %s", tenure_id_out, _qt_exc)

    try:
        from app.services.realtime_hub import build_session_sync_targets, publish_realtime_update

        targets = build_session_sync_targets(session)
        if getattr(job, "upload_run_id", None):
            targets = [*targets, ("upload_runs", str(job.upload_run_id)), ("upload_runs", "all")]
        extra_payload = (
            {
                "replaced_session_ids": replaced_session_ids,
                "replacement_session_id": str(session.id),
            }
            if replaced_session_ids
            else None
        )
        publish_realtime_update(
            scope="workspace",
            resource_id=str(draft.id),
            summary="Extraction completed",
            targets=targets,
            extra_payload=extra_payload,
        )
    except Exception:
        pass

    logger.info("Job %s: review saved and job marked complete (session=%s, draft=%s, tenure=%s)", job.id, session.id, draft.id, tenure_id_out)


def run_one_job(
    db,
    settings,
    *,
    worker_id: str,
    storage: SupabaseStorage | None = None,
    pacer: PacerSentinel | None = None,
    job_types: list[str] | tuple[str, ...] | None = None,
) -> Job | None:
    """Claim and synchronously run at most one heavy task."""
    if storage is None:
        try:
            storage = SupabaseStorage(settings)
        except Exception:
            storage = None

    job = claim_next_job(db, worker_id=worker_id, lease_seconds=300, job_types=job_types)
    if job is None:
        return None
    # Capture plain strings before slow extraction may release/reacquire the DB session.
    job_id = str(job.id)
    job_type = str(job.job_type)
    upload_run_id = str(getattr(job, "upload_run_id", None) or "") or None
    returned_job: Job = job
    logger.info(
        "Worker [%s] claimed job %s (type=%s, attempt=%s/%s)",
        worker_id,
        job_id,
        job_type,
        job.attempt,
        job.max_attempts,
    )
    from app.services.ai_fleet_gateway import QuotaExhaustedError, compute_next_pt_midnight_utc, get_fleet_gateway

    try:
        if job_type == "extract_pdf":
            process_extraction_job(db, settings, job, worker_id=worker_id, storage=storage, pacer=pacer)
        elif job_type == "render_pdf":
            process_render_job(db, settings, job, worker_id=worker_id, storage=storage)
        else:
            raise JobProcessingError("unsupported_job", "This background task is not supported.")
        logger.info("Job %s (%s) finished successfully", job_id, job_type)
    except QuotaExhaustedError as exc:
        db.rollback()
        fresh_job = db.get(Job, job_id)
        if fresh_job is not None:
            if exc.is_daily_exhausted:
                resume_at = exc.resume_at_utc or compute_next_pt_midnight_utc()
                requeue_job_for_quota(
                    db,
                    fresh_job,
                    worker_id=worker_id,
                    resume_at=resume_at,
                    pause_daily=True,
                    reason=exc.reason,
                )
                get_fleet_gateway().record_fleet_event(
                    level="warn",
                    event_type="paused_quota",
                    job_id=job_id,
                    upload_run_id=upload_run_id,
                    message=f"Paused job {job_id} until PT midnight ({resume_at.isoformat()}): {exc.reason}",
                    db=db,
                )
                db.commit()
            else:
                wait_s = max(5.0, min(float(exc.wait_seconds or 15.0), 120.0))
                resume_at = datetime.now(timezone.utc) + timedelta(seconds=wait_s)
                requeue_job_for_quota(
                    db,
                    fresh_job,
                    worker_id=worker_id,
                    resume_at=resume_at,
                    pause_daily=False,
                    reason=exc.reason,
                )
            try:
                from app.services.realtime_hub import publish_realtime_update

                publish_realtime_update(
                    scope="upload_runs",
                    resource_id=upload_run_id or "all",
                    summary="Batch paused on Gemini quota" if exc.is_daily_exhausted else "Job waiting for rate limit window",
                    targets=[("upload_runs", "all")],
                )
            except Exception:
                pass
            returned_job = fresh_job
    except JobProcessingError as exc:
        logger.error(
            "Job %s (%s) failed with JobProcessingError: [%s] %s",
            job_id,
            job_type,
            exc.code,
            exc.safe_message,
        )
        db.rollback()
        fresh_job = db.get(Job, job_id)
        if fresh_job is not None:
            permanently_failed = fail_job(db, fresh_job, worker_id=worker_id, code=exc.code, message=exc.safe_message)
            if upload_run_id:
                try:
                    from app.services.upload_run_service import sync_upload_run_status

                    sync_upload_run_status(db, upload_run_id)
                    db.commit()
                except Exception:
                    pass
            if permanently_failed:
                _safe_notify_job_failed(
                    db,
                    job=fresh_job,
                    upload_run_id=upload_run_id,
                    error_code=exc.code,
                    error_message=exc.safe_message,
                )
            returned_job = fresh_job
    except AIExtractionUnavailableException as exc:
        logger.error(
            "Job %s (%s) AI extraction temporarily unavailable (%s): %s",
            job_id,
            job_type,
            getattr(exc, "status_code", 503),
            exc.message,
        )
        db.rollback()
        fresh_job = db.get(Job, job_id)
        if fresh_job is not None:
            is_transient_ai = (
                getattr(exc, "status_code", 503) in (429, 502, 503, 504)
                and "no gemini api key" not in str(exc.message or "").lower()
            )
            if is_transient_ai:
                resume_at = datetime.now(timezone.utc) + timedelta(seconds=25)
                requeue_job_for_quota(
                    db,
                    fresh_job,
                    worker_id=worker_id,
                    resume_at=resume_at,
                    pause_daily=False,
                    reason=exc.message,
                )
                get_fleet_gateway().record_fleet_event(
                    level="warn",
                    event_type="requeue_transient_503",
                    job_id=job_id,
                    upload_run_id=upload_run_id,
                    message=f"Requeued job {job_id} for +25s retry on transient AI HTTP {getattr(exc, 'status_code', 503)}: {exc.message[:160]}",
                    db=db,
                )
                db.commit()
                try:
                    from app.services.realtime_hub import publish_realtime_update

                    publish_realtime_update(
                        scope="upload_runs",
                        resource_id=upload_run_id or "all",
                        summary="Job waiting for AI model availability",
                        targets=[("upload_runs", "all")],
                    )
                except Exception:
                    pass
                returned_job = fresh_job
            else:
                permanently_failed = fail_job(
                    db,
                    fresh_job,
                    worker_id=worker_id,
                    code="ai_quota_exhausted",
                    message=exc.message,
                )
                if upload_run_id:
                    try:
                        from app.services.upload_run_service import sync_upload_run_status

                        sync_upload_run_status(db, upload_run_id)
                        db.commit()
                    except Exception:
                        pass
                if permanently_failed:
                    _safe_notify_job_failed(
                        db,
                        job=fresh_job,
                        upload_run_id=upload_run_id,
                        error_code="ai_quota_exhausted",
                        error_message=exc.message,
                    )
                returned_job = fresh_job
    except RenderJobProcessingError as exc:
        logger.error(
            "Job %s (%s) failed with RenderJobProcessingError: [%s] %s",
            job_id,
            job_type,
            exc.code,
            exc.safe_message,
        )
        db.rollback()
        fresh_job = db.get(Job, job_id)
        if fresh_job is not None:
            fail_job(db, fresh_job, worker_id=worker_id, code=exc.code, message=exc.safe_message)
            returned_job = fresh_job
    except Exception as exc:
        logger.exception("Job %s (%s) failed with unhandled exception", job_id, job_type)
        db.rollback()
        fresh_job = db.get(Job, job_id)
        if fresh_job is not None:
            err_code, err_msg, retryable = _classify_unhandled_job_error(
                exc,
                will_retry=(fresh_job.attempt < fresh_job.max_attempts),
            )
            permanently_failed = fail_job(
                db,
                fresh_job,
                worker_id=worker_id,
                code=err_code,
                message=err_msg,
                retryable=retryable,
            )
            if upload_run_id:
                try:
                    from app.services.upload_run_service import sync_upload_run_status

                    sync_upload_run_status(db, upload_run_id)
                    db.commit()
                except Exception:
                    pass
            if permanently_failed:
                _safe_notify_job_failed(
                    db,
                    job=fresh_job,
                    upload_run_id=upload_run_id,
                    error_code=err_code,
                    error_message=err_msg,
                )
            returned_job = fresh_job
    return returned_job


def _classify_unhandled_job_error(exc: Exception, *, will_retry: bool) -> tuple[str, str, bool]:
    """Map unhandled exceptions to safe, actionable diagnostics without leaking customer PII."""
    if isinstance(exc, (IntegrityError, DataError, ProgrammingError)):
        orig = getattr(exc, "orig", None)
        orig_text = str(orig or exc).lower()
        if "uq_draft_benefit" in orig_text:
            msg = "A duplicate benefit entry was detected while applying benefits. Please click Retry."
        elif "tracked_vehicles" in orig_text or "chassis" in orig_text or "engine" in orig_text or "plate" in orig_text:
            msg = "Could not match vehicle plate, chassis, or engine cleanly to the master vehicle registry. You can inspect or edit it directly."
        elif "customer" in orig_text or "id_number" in orig_text:
            msg = "Customer identity matched an existing profile conflict. Please check NRIC / BRN or retry."
        else:
            msg = "Could not save one of the extracted records due to a duplicate or formatting conflict. Please click Retry or inspect the uploaded PDF."
        return ("database_integrity_error", msg, False)
    exc_name = type(exc).__name__
    if will_retry:
        return (
            "processing_failed",
            f"Extraction step encountered {exc_name} and is scheduled for retry.",
            True,
        )
    return (
        "processing_failed",
        f"Extraction failed permanently due to {exc_name}. Please retry or replace the PDF.",
        False,
    )


def _safe_notify_job_failed(
    db,
    *,
    job: Job,
    upload_run_id: str | None,
    error_code: str,
    error_message: str,
) -> None:
    try:
        from app.services.notification_service import notify_extraction_job_failed

        notify_extraction_job_failed(
            db,
            job=job,
            upload_run_id=upload_run_id,
            error_code=error_code,
            error_message=error_message,
        )
    except Exception:
        logger.warning("Failed to dispatch permanent job failure notification for job %s", getattr(job, "id", "?"))
