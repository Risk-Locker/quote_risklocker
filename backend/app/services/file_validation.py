"""Upload validation helpers kept free of web/database dependencies for testing."""

from __future__ import annotations

import io
from pathlib import Path


ALLOWED_UPLOADS = {
    ".pdf": {"application/pdf"},
}

ALLOWED_IMAGE_UPLOADS = {
    ".png": {"image/png"},
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".webp": {"image/webp"},
}


def display_filename(filename: str | None) -> str:
    name = Path(filename or "quotation").name
    cleaned = "".join(ch if ch.isalnum() or ch in {".", "-", "_", " "} else "_" for ch in name).strip()
    return cleaned[:180] or "quotation"


def _validate_magic_bytes(suffix: str, data: bytes) -> None:
    if suffix == ".pdf":
        if not data.startswith(b"%PDF"):
            raise ValueError("File type does not match the selected file.")
    elif suffix == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid PNG image file.")
    elif suffix in {".jpg", ".jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise ValueError("Invalid JPEG image file.")
    elif suffix == ".webp":
        if not (len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP"):
            raise ValueError("Invalid WEBP image file.")


def validate_upload_bytes(
    filename: str | None,
    content_type: str | None,
    data: bytes,
    max_bytes: int = 1024 * 1024,
    *,
    allow_images: bool = False,
) -> str:
    suffix = Path(filename or "").suffix.lower()
    allowed_map = {**ALLOWED_UPLOADS, **ALLOWED_IMAGE_UPLOADS} if allow_images else ALLOWED_UPLOADS
    if suffix not in allowed_map:
        raise ValueError("Upload a PDF or image file (PNG, JPG, WEBP)." if allow_images else "Upload a PDF file.")
    if not data:
        raise ValueError("The selected file is empty." if allow_images else "The selected PDF is empty.")
    if len(data) > max_bytes:
        size_mb = max_bytes / (1024 * 1024)
        raise ValueError(f"Each file must be {size_mb:g}MB or smaller.")

    normalized_type = (content_type or "").split(";")[0].lower()
    if normalized_type and normalized_type not in allowed_map[suffix]:
        raise ValueError("File type does not match the selected file.")

    _validate_magic_bytes(suffix, data)
    return suffix


def _convert_image_bytes_to_pdf(suffix: str, data: bytes) -> bytes:
    """Losslessly wrap a validated PNG/JPG/WEBP image into a single-page PDF."""
    ext = suffix.lstrip(".")
    try:
        import fitz

        doc = fitz.open(stream=data, filetype=ext)
        try:
            pdf_bytes = doc.convert_to_pdf()
        finally:
            doc.close()
        if isinstance(pdf_bytes, (bytes, bytearray)) and bytes(pdf_bytes).startswith(b"%PDF"):
            return bytes(pdf_bytes)
    except Exception:
        pass

    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        rgb = img.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="PDF", resolution=150.0)
        out = buf.getvalue()
        if not out.startswith(b"%PDF"):
            raise ValueError("Failed to convert uploaded image into PDF.")
        return out


def normalize_upload_to_pdf(
    filename: str | None,
    content_type: str | None,
    data: bytes,
    max_bytes: int = 1024 * 1024,
) -> tuple[str, bytes, bool]:
    """Validate PDF or image upload and normalize images to a 1-page PDF preserving filename stem."""
    suffix = validate_upload_bytes(filename, content_type, data, max_bytes, allow_images=True)
    clean_name = display_filename(filename)
    if suffix == ".pdf":
        return clean_name, data, False
    pdf_bytes = _convert_image_bytes_to_pdf(suffix, data)
    stem = Path(clean_name).stem or "quotation"
    pdf_name = f"{stem[:175]}.pdf"
    return pdf_name, pdf_bytes, True
