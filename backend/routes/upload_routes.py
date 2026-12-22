"""CSV upload API routes for Local and AWS modes."""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from backend.models.schemas import SyncJob, UploadRecord
from backend.routes import error_response
from backend.utils.time_utils import utc_now_iso

upload_bp = Blueprint("uploads", __name__)


@upload_bp.post("/api/uploads")
def upload_csv():
    if "file" not in request.files:
        return error_response("MISSING_FILE", "Please attach a CSV file under form field 'file'.", 400)

    uploaded = request.files["file"]
    raw_name = uploaded.filename or ""
    # Strip any client directory parts while preserving a safe display filename.
    display_name = Path(raw_name).name.strip()
    if not display_name:
        return error_response("EMPTY_FILENAME", "Selected file has no filename.", 400)

    if Path(display_name).suffix.lower() != ".csv":
        return error_response(
            "INVALID_FILE_TYPE",
            "Only .csv files are supported.",
            400,
        )

    config = current_app.extensions["syncflow_config"]
    file_storage = current_app.extensions["file_storage"]
    job_repo = current_app.extensions["job_repo"]
    logger = current_app.extensions["syncflow_logger"]

    # Inspect size safely before persisting.
    uploaded.stream.seek(0, 2)
    size_bytes = uploaded.stream.tell()
    uploaded.stream.seek(0)

    if size_bytes == 0:
        return error_response("EMPTY_FILE", "Uploaded CSV file is empty.", 400)

    if size_bytes > config.max_content_length:
        max_mb = config.max_content_length / (1024 * 1024)
        return error_response(
            "FILE_TOO_LARGE",
            f"File exceeds the maximum upload limit of {max_mb:.1f} MB.",
            413,
        )

    safe_name = secure_filename(display_name) or "upload.csv"

    if config.mode == "AWS":
        return _handle_aws_upload(
            uploaded=uploaded,
            display_name=display_name,
            safe_name=safe_name,
            size_bytes=size_bytes,
            config=config,
            file_storage=file_storage,
            job_repo=job_repo,
            logger=logger,
        )

    stored = file_storage.save_upload(uploaded.stream, safe_name)
    upload_record = UploadRecord(
        upload_id=str(uuid.uuid4()),
        original_filename=display_name,
        stored_filename=stored.stored_filename,
        size_bytes=stored.size_bytes,
        status="uploaded",
        created_at=utc_now_iso(),
    )
    job_repo.create_upload(upload_record)
    logger.info(
        "Uploaded file upload_id=%s original_filename=%s size_bytes=%d",
        upload_record.upload_id,
        upload_record.original_filename,
        upload_record.size_bytes,
    )
    return jsonify(upload_record.to_public_dict()), 201


def _handle_aws_upload(
    *,
    uploaded,
    display_name: str,
    safe_name: str,
    size_bytes: int,
    config,
    file_storage,
    job_repo,
    logger,
):
    """Create job metadata in DynamoDB FIRST, then upload to S3 at uploads/YYYY/MM/DD/<job_id>.csv."""
    upload_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    now_iso = utc_now_iso()
    object_key = file_storage.build_dated_key(job_id, ext=".csv")

    upload_record = UploadRecord(
        upload_id=upload_id,
        original_filename=display_name,
        stored_filename=object_key,
        size_bytes=size_bytes,
        status="processing",
        created_at=now_iso,
    )
    queued_job = SyncJob(
        job_id=job_id,
        upload_id=upload_id,
        original_filename=display_name,
        stored_filename=object_key,
        status="queued",
        created_at=now_iso,
    )

    # Create job record before writing to S3 so S3 ObjectCreated -> Lambda always finds the job.
    job_repo.create_upload(upload_record)
    job_repo.create_job(queued_job)

    try:
        file_storage.save_upload(
            uploaded.stream,
            safe_name,
            object_key=object_key,
            metadata={
                "job_id": job_id,
                "upload_id": upload_id,
                "original_filename": safe_name,
            },
        )
    except Exception:
        logger.exception("Failed uploading CSV to S3 for job_id=%s", job_id)
        queued_job.status = "failed"
        queued_job.completed_at = utc_now_iso()
        queued_job.error_summary = "Failed to upload CSV file to Amazon S3."
        job_repo.update_job(queued_job)
        job_repo.mark_upload_status(upload_id, "failed")
        return error_response("S3_UPLOAD_FAILED", "Failed to store CSV file in Amazon S3.", 502)

    if config.sqs_queue_url:
        dispatcher = current_app.extensions["job_dispatcher"]
        dispatcher.dispatch(job_id)

    logger.info(
        "Uploaded CSV to S3 and queued job_id=%s upload_id=%s original_filename=%s size_bytes=%d",
        job_id,
        upload_id,
        display_name,
        size_bytes,
    )

    payload = upload_record.to_public_dict()
    payload["job_id"] = job_id
    payload["status"] = queued_job.status
    payload["mode"] = config.mode
    return jsonify(payload), 202
