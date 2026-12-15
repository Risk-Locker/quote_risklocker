"""Secure upload, extraction, and draft creation flow."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.extraction.company_resolution import build_companies_payload
from app.extraction.sandbox import extract_with_limits
from app.models.enums import AccountStatus, RecordStatus, StorageStatus
from app.models.tables import AppSetting, Batch, BenefitConcept, CompanyAlias, DraftSourceLineDecision, ExtractionBenefitLine, ExtractionRecord, FieldAlias, InsuranceCompany, InsuranceTenure, QuotationDraft, UploadedFile, VehicleBrand, VehicleModel, new_id
from app.services.catalog_review_service import auto_apply_extracted_benefits, initialize_catalog_review, pin_catalog_context, seed_base_benefits
from app.services.document_security import quarantined_pdf
from app.services.file_validation import display_filename, validate_upload_bytes
from app.services.session_service import create_session
from app.shared.text_utils import strip_nul_bytes
from app.storage.supabase import StorageError, SupabaseStorage


logger = logging.getLogger(__name__)


def _source_key(now: datetime, batch_id: str, uploaded_file_id: str) -> str:
    return f"source/{now:%Y}/{now:%m}/{batch_id}/{uploaded_file_id}.pdf"


def _cannot_read_result() -> dict:
    draft_dict = {
        "status": RecordStatus.CANNOT_READ.value,
        "fields": {},
        "warnings": ["PDF accepted; reading could not be completed"],
    }
    return {
        "full_record": {
            "method_summary": ["PDF accepted; reading could not be completed"],
            "raw_text": "",
            "ocr_text": "",
            "page_text": [],
            "words": [],
            "blocks": [],
            "tables": [],
            "images": [],
            "regions": [],
            "candidates": {},
            "warnings": ["PDF accepted; reading could not be completed"],
            "reading_quality": "cannot_read",
            "benefit_lines": [],
            "company_resolution": {"status": "unmatched", "company_id": None},
        },
        "draft": draft_dict,
        "draft_record": draft_dict,
    }


def _persist_upload(
    db: Session,
    settings: Settings,
    *,
    batch_id: str,
    owner_id: str,
    uploaded_id: str,
    filename: str,
    enhanced_reading: bool,
    now: datetime,
    stored,
    scan: dict,
    result: dict,
    is_test: bool = False,
) -> None:
    full = result["full_record"]
    draft_data = result["draft_record"]
    uploaded = UploadedFile(
        id=uploaded_id,
        batch_id=batch_id,
        owner_id=owner_id,
        original_filename=filename,
        content_type="application/pdf",
        storage_path=stored.object_key,
        storage_provider="supabase",
        storage_bucket=stored.bucket,
        storage_status=StorageStatus.AVAILABLE.value,
        storage_sha256=stored.sha256,
        storage_etag=stored.etag,
        storage_stored_at=now,
        storage_expires_at=None,
        security_scan=scan,
        size_bytes=stored.size_bytes,
        status=draft_data["status"],
        enhanced_reading=enhanced_reading,
        is_test=is_test,
        simple_issue=(
            "Please check this value."
            if draft_data["status"] == RecordStatus.CHECK_NEEDED.value
            else "Cannot Read" if draft_data["status"] == RecordStatus.CANNOT_READ.value else None
        ),
    )
    db.add(uploaded)
    db.flush()
    clean_full = strip_nul_bytes(full)
    clean_draft_fields = strip_nul_bytes(draft_data["fields"])
    clean_draft_warnings = strip_nul_bytes(draft_data["warnings"])
    extraction_rec = ExtractionRecord(
        uploaded_file_id=uploaded.id,
        method_summary=clean_full["method_summary"],
        raw_text=clean_full["raw_text"],
        ocr_text=clean_full["ocr_text"],
        page_text=clean_full["page_text"],
        words=clean_full["words"],
        blocks=clean_full["blocks"],
        tables=clean_full["tables"],
        images=clean_full["images"],
        regions=clean_full["regions"],
        candidates=clean_full["candidates"],
        warnings=clean_full["warnings"],
        reading_quality=clean_full["reading_quality"],
    )
    db.add(extraction_rec)
    db.add(
        QuotationDraft(
            uploaded_file_id=uploaded.id,
            owner_id=owner_id,
            status=draft_data["status"],
            fields=clean_draft_fields,
            warnings=clean_draft_warnings,
        )
    )
    db.flush()
    detected = (draft_data.get("fields") or {}).get("insurance_company", {}).get("value")
    draft = db.scalar(select(QuotationDraft).where(QuotationDraft.uploaded_file_id == uploaded.id))
    if draft:
        session = create_session(db, owner_id, uploaded.id, draft.id, detected, is_test=is_test)
        company_id = (full.get("company_resolution") or {}).get("company_id")
        if company_id:
            draft.company_id = company_id
            uploaded.insurance_company_id = company_id
            initialize_catalog_review(db, draft)

        new_lines = []
        for source in (full.get("benefit_lines") or []):
            line_id = str(source.get("line_id") or "")
            if not line_id:
                continue
            line = ExtractionBenefitLine(
                id=new_id(),
                extraction_record_id=extraction_rec.id,
                line_id=line_id,
                raw_label=str(source.get("raw_label") or ""),
                normalized_label=str(source.get("normalized_label") or source.get("raw_label") or "")[:500],
                page_number=source.get("page_number") or 1,
                section=source.get("section"),
                source_scope=str(source.get("source_scope") or "selected"),
                line_kind=str(source.get("line_kind") or "benefit_candidate"),
                inclusion_state=str(source.get("inclusion_state") or "selected"),
                evidence=source.get("evidence") or {},
                candidate_mappings=source.get("candidate_mappings") or [],
                extracted_value=source.get("extracted_value"),
            )
            db.add(line)
            new_lines.append(line)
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

        revision = pin_catalog_context(db, draft)
        if revision:
            seed_base_benefits(db, draft, revision)
        auto_apply_extracted_benefits(db, draft)

        fields_dict = draft_data.get("fields") or {}
        raw_plate = fields_dict.get("vehicle_no", {}).get("value") or fields_dict.get("vehicle_number", {}).get("value")
        from app.services.vehicle_tracking_service import normalize_plate
        norm_plate = normalize_plate(raw_plate)
        customer = (fields_dict.get("customer_name", {}).get("value") or fields_dict.get("insured_name", {}).get("value") or "").strip()
        raw_id = (
            fields_dict.get("ic_or_brn", {}).get("value")
            or fields_dict.get("ic_no", {}).get("value")
            or fields_dict.get("customer_ic", {}).get("value")
            or fields_dict.get("brn", {}).get("value")
        )
        phone = (
            fields_dict.get("phone", {}).get("value")
            or fields_dict.get("phone_number", {}).get("value")
            or fields_dict.get("contact_number", {}).get("value")
        )
        email = (
            fields_dict.get("email", {}).get("value")
            or fields_dict.get("email_address", {}).get("value")
        )
        address = (
            fields_dict.get("address", {}).get("value")
            or fields_dict.get("insured_address", {}).get("value")
        )
        chassis = (
            fields_dict.get("chassis_no", {}).get("value")
            or fields_dict.get("chassis_number", {}).get("value")
            or fields_dict.get("vin", {}).get("value")
        )
        engine = (
            fields_dict.get("engine_no", {}).get("value")
            or fields_dict.get("engine_number", {}).get("value")
        )
        valid_until = (
            fields_dict.get("cover_end_date", {}).get("value")
            or fields_dict.get("valid_until", {}).get("value")
            or fields_dict.get("issue_date", {}).get("value")
        )
        model = fields_dict.get("car_model", {}).get("value")
        brand = fields_dict.get("car_brand", {}).get("value")

        cust_account = None
        veh = None

        if not is_test:
            # Customer Account Entity Resolution & Government ID Deduplication (Production only)
            from app.services.customer_account_service import resolve_or_create_customer
            from app.services.vehicle_tracking_service import get_or_create_vehicle_tracking

            cust_account, discrepancies = resolve_or_create_customer(
                db=db,
                raw_name=customer,
                raw_id=raw_id,
                phone=phone,
                email=email,
                address=address,
            )
            if cust_account:
                session.customer_id = cust_account.id
                if discrepancies:
                    curr_opts = draft.display_options or {}
                    curr_opts["customer_discrepancies"] = discrepancies
                    draft.display_options = curr_opts

            # Vehicle Tracking with fallback to Chassis number
            veh, owner_alert = get_or_create_vehicle_tracking(
                db=db,
                vehicle_no=norm_plate,
                customer_name=customer,
                validity_date=valid_until,
                session_id=session.id,
                brand=brand,
                model=model,
                chassis_no=chassis,
                engine_no=engine,
                customer_id=cust_account.id if cust_account else None,
            )
            if veh:
                session.tracked_vehicle_id = veh.id
            if owner_alert:
                curr_opts = draft.display_options or {}
                curr_opts["owner_change_alert"] = owner_alert
                draft.display_options = curr_opts

        from app.services.insurance_tenure_service import (
            compute_quotation_content_hash,
            evaluate_tenure_ingestion,
            is_valid_chassis,
            normalize_chassis,
            resolve_or_create_tenure,
        )
        from app.services.vehicle_tracking_service import is_valid_malaysian_plate

        clean_chassis = normalize_chassis(chassis)
        if not is_valid_malaysian_plate(norm_plate) and is_valid_chassis(clean_chassis):
            norm_plate = clean_chassis
            if isinstance(draft.fields, dict):
                updated_fields = dict(draft.fields)
                prev_vno = updated_fields.get("vehicle_no")
                if isinstance(prev_vno, dict):
                    updated_fields["vehicle_no"] = {**prev_vno, "value": clean_chassis, "status": "ready"}
                else:
                    updated_fields["vehicle_no"] = {"value": clean_chassis, "status": "ready", "warnings": [], "message": ""}
                draft.fields = updated_fields
                fields_dict = updated_fields
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(draft, "fields")

        cover_start = fields_dict.get("cover_start_date", {}).get("value") or fields_dict.get("issue_date", {}).get("value")
        cover_end = fields_dict.get("cover_end_date", {}).get("value") or valid_until

        tenure = None
        if session.tenure_id:
            tenure = db.get(InsuranceTenure, session.tenure_id)
        if not tenure:
            tenure = resolve_or_create_tenure(
                db=db,
                vehicle_no=norm_plate or (veh.vehicle_no if veh else (clean_chassis or "UNPLATED")),
                customer_name=customer,
                start_date=cover_start,
                end_date=cover_end,
                tracked_vehicle_id=veh.id if veh else None,
                customer_id=cust_account.id if cust_account else None,
                chassis_no=clean_chassis or None,
                engine_no=engine,
            )
        session.tenure_id = tenure.id
        session.coverage_start_date = tenure.coverage_start_date
        session.coverage_end_date = tenure.coverage_end_date

        content_hash = compute_quotation_content_hash(
            fields=fields_dict,
            benefits=draft_data.get("benefits"),
        )
        session.content_hash = content_hash

        action, existing_sess, version = evaluate_tenure_ingestion(
            db=db,
            tenure_id=tenure.id,
            company_name=session.detected_company,
            company_id=draft.company_id,
            content_hash=content_hash,
        )

        curr_opts = draft.display_options or {}
        if action == "SKIP_IDENTICAL" and existing_sess:
            # 100% identical quote already recorded in this tenure -> auto-skip duplicate
            session.status = "trash"  # soft-delete the redundant session
            session.is_tenure_active = False
            session.tenure_version = existing_sess.tenure_version
            curr_opts["duplicate_skipped"] = True
            curr_opts["original_session_id"] = existing_sess.id
            curr_opts["skip_message"] = (
                f"Identical quote for {session.detected_company or 'this insurer'} already active in this tenure (v{existing_sess.tenure_version})."
            )
        else:
            session.tenure_version = version
            session.is_tenure_active = True
            if version > 1:
                curr_opts["tenure_version_notice"] = f"Created revised version v{version} under {session.detected_company or 'insurer'}."
        draft.display_options = curr_opts

        if not is_test:
            # Log initial upload scan activity (production only)
            from app.services.quotation_activity_service import log_quotation_activity
            log_quotation_activity(
                db=db,
                session_id=session.id,
                action_type="upload_scan",
                user_id=owner_id,
                sent_to_client=False,
                summary=f"Scanned quotation for {norm_plate or 'vehicle'}" + (f" ({customer})" if customer else ""),
                status="pending",
            )



async def create_batch_from_uploads(
    db: Session,
    settings: Settings,
    owner_id: str,
    files: list[UploadFile],
    enhanced_reading: bool = False,
    is_test: bool = False,
) -> Batch:
    if not files:
        raise AppError("Choose at least one file to upload.")
    if len(files) > settings.max_upload_files:
        raise AppError(f"Upload up to {settings.max_upload_files} files at a time.")

    storage = SupabaseStorage(settings)
    batch = Batch(
        owner_id=owner_id,
        name=f"Upload batch ({len(files)} files)",
        status=RecordStatus.PREPARING.value,
        enhanced_reading_requested=enhanced_reading,
        is_test=is_test,
    )
    db.add(batch)
    db.flush()

    db_aliases = {f.field_name: f.aliases for f in db.scalars(select(FieldAlias)).all()} if db else None
    db_brands: list[str] = []
    db_models: list[str] = []
    for b in db.scalars(select(VehicleBrand)).all():
        db_brands.append(b.name)
        db_brands.extend(b.aliases or [])
    for m in db.scalars(select(VehicleModel)).all():
        db_models.append(m.name)
        db_models.extend(m.aliases or [])

    db_companies = None
    if db:
        company_rows = db.scalars(
            select(InsuranceCompany).where(InsuranceCompany.status == AccountStatus.ACTIVE.value)
        ).all()
        alias_rows = db.scalars(
            select(CompanyAlias).where(CompanyAlias.status == AccountStatus.ACTIVE.value)
        ).all()
        db_companies = build_companies_payload(company_rows, alias_rows)

    db_benefit_concepts = [
        {
            "concept_id": concept.id,
            "concept_key": concept.concept_key,
            "label": concept.label,
        }
        for concept in db.scalars(select(BenefitConcept)).all()
    ] if db else None

    prompt_override = None
    if db:
        setting = db.get(AppSetting, "ai_system_prompt")
        if setting and isinstance(setting.value, dict) and str(setting.value.get("text") or "").strip():
            prompt_override = str(setting.value["text"]).strip()

    upload_failures: list[dict] = []
    for file in files:
        filename = display_filename(file.filename)
        stored_key: str | None = None
        try:
            data = await file.read()
            validate_upload_bytes(file.filename, file.content_type, data, settings.max_upload_bytes)
            now = datetime.now(timezone.utc)
            uploaded_id = new_id()
            with quarantined_pdf(data, settings) as (quarantine_path, scan):
                try:
                    result = extract_with_limits(
                        quarantine_path,
                        enhanced_reading=enhanced_reading,
                        source_filename=filename,
                        db_aliases=db_aliases,
                        db_brands=db_brands,
                        db_models=db_models,
                        db_companies=db_companies,
                        db_benefit_concepts=db_benefit_concepts,
                        prompt_override=prompt_override,
                    )
                except Exception as exc:
                    logger.warning("Extraction failed for %s: %s", filename, exc)
                    result = _cannot_read_result()
                object_key = _source_key(now, batch.id, uploaded_id)
                stored = storage.upload_pdf(object_key, data)
                stored_key = stored.object_key

            with db.begin_nested():
                _persist_upload(
                    db,
                    settings,
                    batch_id=batch.id,
                    owner_id=owner_id,
                    uploaded_id=uploaded_id,
                    filename=filename,
                    enhanced_reading=enhanced_reading,
                    now=now,
                    stored=stored,
                    scan=scan,
                    result=result,
                    is_test=is_test,
                )
        except (ValueError, StorageError) as exc:
            if stored_key:
                try:
                    storage.delete_pdf(stored_key)
                except StorageError as cleanup_exc:
                    logger.warning("Could not clean up uploaded file %s: %s", stored_key, cleanup_exc)
            upload_failures.append({"filename": filename, "message": str(exc)})
            continue
        except Exception as exc:
            logger.exception("Upload preparation failed for %s", filename)
            if stored_key:
                try:
                    storage.delete_pdf(stored_key)
                except StorageError as cleanup_exc:
                    logger.warning("Could not clean up uploaded file %s: %s", stored_key, cleanup_exc)
            upload_failures.append({"filename": filename, "message": "This PDF could not be prepared."})
            continue

    db.flush()
    statuses = {item.status for item in batch.files}
    if not batch.files or upload_failures or RecordStatus.CANNOT_READ.value in statuses or RecordStatus.CHECK_NEEDED.value in statuses:
        batch.status = RecordStatus.CHECK_NEEDED.value
    else:
        batch.status = RecordStatus.READY.value
    db.commit()
    db.refresh(batch)
    setattr(batch, "_upload_failures", upload_failures)
    return batch


def serialize_file(file: UploadedFile) -> dict:
    draft_id = file.draft.id if file.draft else None
    return {
        "id": file.id,
        "draft_id": draft_id,
        "filename": file.original_filename,
        "status": file.status,
        "pdf_status": file.storage_status,
        "pdf_expires_at": file.storage_expires_at.isoformat() if file.storage_expires_at else None,
        "enhanced_reading": file.enhanced_reading,
        "simple_issue": file.simple_issue,
        "created_at": file.created_at.isoformat(),
    }


def serialize_batch(batch: Batch) -> dict:
    return {
        "id": batch.id,
        "name": batch.name,
        "status": batch.status,
        "created_at": batch.created_at.isoformat(),
        "files": [serialize_file(file) for file in batch.files if not file.deleted_at],
        "failed_files": getattr(batch, "_upload_failures", []),
    }
