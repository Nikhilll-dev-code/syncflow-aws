"""AWS Lambda entry point for SyncFlow (S3 ObjectCreated / SQS -> Lambda -> DynamoDB -> SNS)."""

from __future__ import annotations

import json
import logging
import urllib.parse
import uuid
from pathlib import Path

from backend.adapters.cloudwatch_logging import configure_cloudwatch_logging
from backend.adapters.dynamodb_repository import (
    DynamoDBCustomerRepository,
    DynamoDBJobRepository,
)
from backend.adapters.notifications import SNSNotificationService
from backend.adapters.s3_storage import S3FileStorage
from backend.config import AppConfig
from backend.models.schemas import SyncJob, UploadRecord
from backend.services.csv_reader import CSVSourceReader
from backend.services.sync_engine import SyncEngine
from backend.utils.time_utils import utc_now_iso


def build_lambda_dependencies(
    config: AppConfig,
    *,
    s3_client=None,
    dynamodb_resource=None,
    sns_client=None,
    logger: logging.Logger | None = None,
) -> tuple[SyncEngine, S3FileStorage, DynamoDBJobRepository, logging.Logger]:
    """Assemble SyncEngine with AWS adapters using IAM role credentials (independent of Flask)."""
    config.validate_aws_config(require_sqs=False)
    active_logger = logger or configure_cloudwatch_logging(level=config.aws_log_level)

    file_storage = S3FileStorage(
        bucket_name=config.s3_bucket_name,
        prefix=config.s3_upload_prefix,
        region_name=config.aws_region,
        s3_client=s3_client,
    )
    customer_repo = DynamoDBCustomerRepository(
        table_name=config.dynamodb_customers_table,
        region_name=config.aws_region,
        dynamodb_resource=dynamodb_resource,
    )
    job_repo = DynamoDBJobRepository(
        uploads_table_name=config.dynamodb_uploads_table,
        jobs_table_name=config.dynamodb_jobs_table,
        row_results_table_name=config.dynamodb_row_results_table,
        region_name=config.aws_region,
        dynamodb_resource=dynamodb_resource,
    )
    notification_service = SNSNotificationService(
        topic_arn=config.sns_topic_arn,
        region_name=config.aws_region,
        sns_client=sns_client,
        logger=active_logger,
    )
    sync_engine = SyncEngine(
        file_storage=file_storage,
        customer_repo=customer_repo,
        job_repo=job_repo,
        source_reader=CSVSourceReader(),
        notification_service=notification_service,
        logger=active_logger,
    )
    return sync_engine, file_storage, job_repo, active_logger


def lambda_handler(
    event: dict,
    _context=None,
    *,
    config_overrides: dict | None = None,
    s3_client=None,
    dynamodb_resource=None,
    sns_client=None,
) -> dict:
    """Process S3 ObjectCreated events and SQS sync job messages idempotently.

    Returns SQS partial batch failure format (`batchItemFailures`) so failed SQS
    records retry and route cleanly to an SQS Dead-Letter Queue (DLQ).
    """
    config = AppConfig.from_env(config_overrides, default_mode="AWS")
    sync_engine, file_storage, job_repo, logger = build_lambda_dependencies(
        config,
        s3_client=s3_client,
        dynamodb_resource=dynamodb_resource,
        sns_client=sns_client,
    )

    records = event.get("Records") or []
    batch_item_failures: list[dict[str, str]] = []
    processed_jobs: list[dict] = []

    for record in records:
        event_source = record.get("eventSource", "")
        message_id = record.get("messageId")
        try:
            if event_source == "aws:sqs":
                body = json.loads(record.get("body") or "{}")
                if "job_id" in body:
                    job = sync_engine.execute_job(str(body["job_id"]))
                    processed_jobs.append(job.to_public_dict())
                elif "Records" in body:
                    for s3_rec in body["Records"]:
                        job = _process_s3_record(s3_rec, sync_engine, file_storage, job_repo, logger)
                        processed_jobs.append(job.to_public_dict())
                else:
                    raise ValueError("Unsupported SQS message payload: missing 'job_id' or S3 'Records'.")
            elif event_source == "aws:s3" or "s3" in record:
                job = _process_s3_record(record, sync_engine, file_storage, job_repo, logger)
                processed_jobs.append(job.to_public_dict())
            else:
                raise ValueError(f"Unsupported Lambda event record source: {event_source}")
        except Exception:
            logger.exception("Failed processing Lambda record message_id=%s", message_id)
            if message_id:
                batch_item_failures.append({"itemIdentifier": message_id})
            else:
                raise

    return {
        "processed_count": len(processed_jobs),
        "jobs": processed_jobs,
        "batchItemFailures": batch_item_failures,
    }


def _process_s3_record(
    s3_record: dict,
    sync_engine: SyncEngine,
    file_storage: S3FileStorage,
    job_repo: DynamoDBJobRepository,
    logger: logging.Logger,
) -> SyncJob:
    s3_info = s3_record.get("s3", {})
    bucket_name = s3_info.get("bucket", {}).get("name", "")
    obj_info = s3_info.get("object", {})
    raw_key = obj_info.get("key", "")
    s3_key = urllib.parse.unquote_plus(raw_key)
    if not s3_key:
        raise ValueError("S3 event record missing object key.")

    # 1. Resolve pre-created job_id from object key stem (uploads/YYYY/MM/DD/<job_id>.csv) or S3 metadata.
    candidate_job_id = _resolve_job_id(s3_key, file_storage)
    if candidate_job_id:
        existing_job = job_repo.get_job(candidate_job_id)
        if existing_job is not None:
            logger.info(
                "Matched existing job_id=%s status=%s for S3 key=%s",
                existing_job.job_id,
                existing_job.status,
                s3_key,
            )
            return sync_engine.execute_job(existing_job.job_id)

    # 2. Fallback for files uploaded directly to S3 outside Flask: derive a deterministic job_id
    #    from (bucket, key, eTag) so duplicate S3 event deliveries still map to one job and are deduped.
    etag = str(obj_info.get("eTag") or "").strip('"')
    deterministic_seed = f"{bucket_name}/{s3_key}/{etag}" if etag else f"{bucket_name}/{s3_key}"
    fallback_job_id = candidate_job_id or str(uuid.uuid5(uuid.NAMESPACE_URL, deterministic_seed))

    existing_fallback = job_repo.get_job(fallback_job_id)
    if existing_fallback is not None:
        return sync_engine.execute_job(existing_fallback.job_id)

    size_bytes = int(obj_info.get("size", 0))
    display_name = Path(s3_key).name or "upload.csv"
    now_iso = utc_now_iso()
    upload_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"upload:{deterministic_seed}"))

    upload = UploadRecord(
        upload_id=upload_id,
        original_filename=display_name,
        stored_filename=s3_key,
        size_bytes=size_bytes,
        status="processing",
        created_at=now_iso,
    )
    job = SyncJob(
        job_id=fallback_job_id,
        upload_id=upload_id,
        original_filename=display_name,
        stored_filename=s3_key,
        status="queued",
        created_at=now_iso,
    )
    job_repo.create_upload(upload)
    job_repo.create_job(job)
    logger.info("Created deterministic job_id=%s from direct S3 event key=%s", job.job_id, s3_key)
    return sync_engine.execute_job(job.job_id)


def _resolve_job_id(s3_key: str, file_storage: S3FileStorage) -> str | None:
    stem = Path(s3_key).stem
    try:
        uuid.UUID(stem)
        return stem
    except ValueError:
        pass

    try:
        metadata = file_storage.get_object_metadata(s3_key)
        meta_job_id = metadata.get("job_id")
        if meta_job_id:
            return meta_job_id
    except Exception:
        # HeadObject may be unavailable if object was removed; caller falls back cleanly.
        return None
    return None
