"""Sync job history, job detail, row outcomes, and error report API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.routes import (
    error_response,
    paginated_payload,
    parse_pagination,
    validate_resource_id,
)

job_bp = Blueprint("jobs", __name__)

VALID_JOB_STATUSES = frozenset(
    {"", "queued", "processing", "completed", "completed_with_errors", "failed"}
)
VALID_OUTCOMES = frozenset(
    {"", "inserted", "updated", "unchanged", "stale", "invalid", "failed"}
)


@job_bp.get("/api/sync-jobs")
def list_sync_jobs():
    status = request.args.get("status", "").strip()
    if status not in VALID_JOB_STATUSES:
        return error_response("INVALID_STATUS", f"Unsupported job status filter: {status}", 400)

    try:
        page, page_size = parse_pagination(default_page_size=20)
    except ValueError as exc:
        return error_response("INVALID_PAGINATION", str(exc), 400)

    reporting = current_app.extensions["reporting_service"]
    jobs, total = reporting.list_jobs(status=status, page=page, page_size=page_size)
    return jsonify(
        paginated_payload([j.to_public_dict() for j in jobs], total, page, page_size)
    )


@job_bp.get("/api/sync-jobs/<job_id>")
def get_sync_job(job_id: str):
    try:
        clean_id = validate_resource_id(job_id, "job_id")
    except ValueError as exc:
        return error_response("INVALID_JOB_ID", str(exc), 400)

    reporting = current_app.extensions["reporting_service"]
    job = reporting.get_job(clean_id)
    if job is None:
        return error_response("JOB_NOT_FOUND", f"Sync job '{clean_id}' was not found.", 404)

    return jsonify(job.to_public_dict())


@job_bp.get("/api/sync-jobs/<job_id>/rows")
def list_sync_job_rows(job_id: str):
    try:
        clean_id = validate_resource_id(job_id, "job_id")
    except ValueError as exc:
        return error_response("INVALID_JOB_ID", str(exc), 400)

    outcome = request.args.get("outcome", "").strip()
    if outcome not in VALID_OUTCOMES:
        return error_response("INVALID_OUTCOME", f"Unsupported row outcome filter: {outcome}", 400)

    try:
        page, page_size = parse_pagination(default_page_size=50)
    except ValueError as exc:
        return error_response("INVALID_PAGINATION", str(exc), 400)

    reporting = current_app.extensions["reporting_service"]
    job = reporting.get_job(clean_id)
    if job is None:
        return error_response("JOB_NOT_FOUND", f"Sync job '{clean_id}' was not found.", 404)

    rows, total = reporting.list_job_rows(
        job_id=clean_id, outcome=outcome, page=page, page_size=page_size
    )
    payload = paginated_payload([r.to_dict() for r in rows], total, page, page_size)
    payload["job_id"] = clean_id
    return jsonify(payload)


@job_bp.get("/api/errors")
def list_errors():
    raw_job_id = request.args.get("job_id", "").strip()
    if raw_job_id:
        try:
            raw_job_id = validate_resource_id(raw_job_id, "job_id")
        except ValueError as exc:
            return error_response("INVALID_JOB_ID", str(exc), 400)

    try:
        page, page_size = parse_pagination(default_page_size=50)
    except ValueError as exc:
        return error_response("INVALID_PAGINATION", str(exc), 400)

    reporting = current_app.extensions["reporting_service"]
    items, total = reporting.list_errors(job_id=raw_job_id, page=page, page_size=page_size)
    return jsonify(paginated_payload(items, total, page, page_size))
