"""Flask route blueprints and shared API helpers."""

from __future__ import annotations

import math
from flask import jsonify, request


def error_response(code: str, message: str, status_code: int):
    """Return the standardized SyncFlow JSON error payload."""
    return jsonify({"error": {"code": code, "message": message}}), status_code


def parse_pagination(default_page_size: int = 20, max_page_size: int = 100) -> tuple[int, int]:
    """Parse and bound page and page_size query parameters."""
    raw_page = request.args.get("page", "1")
    raw_size = request.args.get("page_size", str(default_page_size))

    try:
        page = int(raw_page)
        page_size = int(raw_size)
    except ValueError as exc:
        raise ValueError("Pagination parameters 'page' and 'page_size' must be integers.") from exc

    if page < 1:
        raise ValueError("Parameter 'page' must be at least 1.")
    if page_size < 1 or page_size > max_page_size:
        raise ValueError(f"Parameter 'page_size' must be between 1 and {max_page_size}.")
    return page, page_size


def paginated_payload(items: list, total: int, page: int, page_size: int) -> dict:
    """Wrap paginated list results consistently."""
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 0
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
    }


def validate_resource_id(value: str, field_name: str = "id") -> str:
    """Reject empty or malformed resource identifiers."""
    clean = (value or "").strip()
    if not clean or len(clean) > 100 or "/" in clean or "\\" in clean or ".." in clean:
        raise ValueError(f"Invalid {field_name}.")
    return clean
