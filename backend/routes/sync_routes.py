"""Sync job creation and dispatch API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.routes import error_response, validate_resource_id
from backend.services.sync_engine import UploadConflictError, UploadNotFoundError

sync_bp = Blueprint("sync", __name__)


@sync_bp.post("/api/sync-jobs")
def start_sync_job():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or "upload_id" not in payload:
        return error_response(
            "INVALID_REQUEST",
            "Request body must be JSON containing 'upload_id'.",
            400,
        )

    try:
        upload_id = validate_resource_id(str(payload.get("upload_id", "")), "upload_id")
    except ValueError as exc:
        return error_response("INVALID_UPLOAD_ID", str(exc), 400)

    sync_engine = current_app.extensions["sync_engine"]
    dispatcher = current_app.extensions["job_dispatcher"]

    try:
        queued_job = sync_engine.create_queued_job(upload_id)
    except UploadNotFoundError as exc:
        return error_response("UPLOAD_NOT_FOUND", str(exc), 404)
    except UploadConflictError as exc:
        return error_response("UPLOAD_ALREADY_PROCESSED", str(exc), 409)

    job = dispatcher.dispatch(queued_job.job_id)
    status_code = 202 if job.status == "queued" else 201
    return jsonify(job.to_public_dict()), status_code
