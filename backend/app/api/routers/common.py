"""Shared API router utilities and helpers."""

from __future__ import annotations

from typing import Any

from fastapi import Response
from fastapi.routing import APIRoute
from app.services.pdf_content import parse_byte_range

_GENERIC_JSON_RESPONSE_TYPES = (dict, dict[str, Any], list[dict], list[dict[str, Any]])


class DecimalNumberAPIRoute(APIRoute):
    """Preserve JSON numeric serialization for Decimal values on generic dict/list routes.

    Pydantic v2 TypeAdapter(dict[str, Any]) serializes Decimal as JSON strings ("120.00"),
    breaking numeric JSON contracts expected by the frontend and API consumers. Clearing
    generic untyped dict response_model delegates serialization to FastAPI's jsonable_encoder,
    which emits JSON numbers while keeping all backend arithmetic strictly in Decimal.
    """

    def __init__(self, path: str, endpoint: Any, *, response_model: Any = None, **kwargs: Any) -> None:
        super().__init__(path, endpoint, response_model=response_model, **kwargs)
        if self.response_field is not None and self.response_field.type_ in _GENERIC_JSON_RESPONSE_TYPES:
            super().__init__(path, endpoint, response_model=None, **kwargs)


def _pdf_response(data: bytes, filename: str, range_header: str | None, download: bool) -> Response:
    selected_range = parse_byte_range(range_header, len(data))
    disposition = "attachment" if download else "inline"
    safe_filename = filename.replace('"', "_").replace("\r", "_").replace("\n", "_")
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f'{disposition}; filename="{safe_filename}"',
        "Cache-Control": "private, no-store",
    }
    if selected_range:
        start, end = selected_range
        headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
        return Response(data[start : end + 1], status_code=206, media_type="application/pdf", headers=headers)
    return Response(data, media_type="application/pdf", headers=headers)
