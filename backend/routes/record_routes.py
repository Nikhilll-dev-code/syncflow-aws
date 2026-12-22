"""Destination customer records API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.routes import error_response, paginated_payload, parse_pagination

record_bp = Blueprint("records", __name__)


@record_bp.get("/api/records")
def list_records():
    query = request.args.get("q", "").strip()
    if len(query) > 120:
        return error_response("QUERY_TOO_LONG", "Search query must be 120 characters or fewer.", 400)

    try:
        page, page_size = parse_pagination(default_page_size=20)
    except ValueError as exc:
        return error_response("INVALID_PAGINATION", str(exc), 400)

    reporting = current_app.extensions["reporting_service"]
    records, total = reporting.list_records(query=query, page=page, page_size=page_size)
    return jsonify(
        paginated_payload([r.to_dict() for r in records], total, page, page_size)
    )
