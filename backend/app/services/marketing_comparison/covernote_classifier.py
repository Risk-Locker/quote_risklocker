"""Cover Note Classifier.

Provides logic to classify whether an intake document is an official Cover Note,
Policy Schedule, or Certificate of Insurance versus a marketing quotation.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session
from app.models.tables import Session as SessionModel


def is_covernote_document(
    session: SessionModel | None,
    db: Session | None = None,
    *,
    allow_mutate: bool = False,
) -> bool:
    """Classify whether a session is an official Cover Note / Policy Schedule / Certificate of Insurance.
    Cover Notes and issued Policies are the bound contract and must NEVER appear as quotation comparison columns.
    """
    if not session:
        return False

    draft = getattr(session, "draft", None)
    draft_opts = getattr(draft, "display_options", None) if draft else None
    manual_override = draft_opts.get("document_type_manual_override") if isinstance(draft_opts, dict) else None
    if manual_override == "quotation":
        return False
    if manual_override == "covernote":
        return True

    doc_t = getattr(session, "document_type", "quotation") or "quotation"
    if doc_t in ("covernote", "unlinked_covernote"):
        return True

    # 1. Inspect original filename
    fn = ""
    if session.uploaded_file:
        fn = (getattr(session.uploaded_file, "original_filename", None) or "").lower()
    if not fn and getattr(session, "display_options", None) and isinstance(session.display_options, dict):
        fn = str(session.display_options.get("filename") or "").lower()
    if not fn and isinstance(draft_opts, dict):
        fn = str(draft_opts.get("filename") or "").lower()

    # 2. Inspect extracted OCR / raw text and optional Gemini classification telemetry
    raw_text = ""
    page_count: int | None = None
    gemini_doc_type: str | None = None
    if draft:
        full_ext = getattr(draft, "full_extraction", None)
        if full_ext and isinstance(full_ext, dict):
            raw_text = str(full_ext.get("raw_text") or full_ext.get("ocr_text") or "")
            page_text = full_ext.get("page_text")
            if isinstance(page_text, list):
                page_count = len(page_text)
            gemini_doc_type = full_ext.get("gemini_document_type")
        if not raw_text:
            ext_data = getattr(draft, "extracted_data", None)
            if ext_data and isinstance(ext_data, dict):
                raw_text = str(ext_data.get("raw_text") or ext_data.get("ocr_text") or "")
    if not raw_text and session.uploaded_file and getattr(session.uploaded_file, "extraction_record", None):
        rec = session.uploaded_file.extraction_record
        raw_text = rec.raw_text or rec.ocr_text or ""

    from app.extraction.candidate_finder import classify_document_type

    doc_type, _meta = classify_document_type(
        text=raw_text,
        filename=fn or None,
        page_count=page_count,
        gemini_doc_type=gemini_doc_type,
        existing_doc_type=doc_t,
        manual_override=manual_override,
    )
    if doc_type == "covernote":
        if allow_mutate and session.document_type != "covernote":
            session.document_type = "covernote"
        return True

    return False
