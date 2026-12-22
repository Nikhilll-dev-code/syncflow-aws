"""Job dispatcher adapters for Local synchronous execution, S3 event triggers, and SQS queuing."""

from __future__ import annotations

import json
import logging

import boto3

from backend.adapters.interfaces import JobRepository
from backend.models.schemas import SyncJob
from backend.services.sync_engine import SyncEngine
from backend.utils.time_utils import utc_now_iso


class LocalJobDispatcher:
    """Executes sync jobs synchronously in local mode."""

    def __init__(self, sync_engine: SyncEngine) -> None:
        self._sync_engine = sync_engine

    def dispatch(self, job_id: str) -> SyncJob:
        return self._sync_engine.execute_job(job_id)


class S3EventJobDispatcher:
    """No-op dispatcher when S3 ObjectCreated directly triggers AWS Lambda."""

    def __init__(self, job_repo: JobRepository, logger: logging.Logger | None = None) -> None:
        self._job_repo = job_repo
        self._logger = logger or logging.getLogger("syncflow.aws")

    def dispatch(self, job_id: str) -> SyncJob:
        job = self._job_repo.get_job(job_id)
        if job is None:
            raise LookupError(f"Sync job '{job_id}' was not found.")
        self._logger.info("Job job_id=%s awaiting S3-triggered Lambda execution", job_id)
        return job


class SQSJobDispatcher:
    """Publishes queued sync job messages to Amazon SQS for asynchronous Lambda processing."""

    def __init__(
        self,
        queue_url: str,
        bucket_name: str,
        job_repo: JobRepository,
        region_name: str = "ap-south-1",
        sqs_client=None,
        logger: logging.Logger | None = None,
    ) -> None:
        if not queue_url:
            raise ValueError("SQS_QUEUE_URL is required for SQSJobDispatcher.")
        self._queue_url = queue_url
        self._bucket_name = bucket_name
        self._job_repo = job_repo
        self._sqs = sqs_client or boto3.client("sqs", region_name=region_name)
        self._logger = logger or logging.getLogger("syncflow.aws")

    def dispatch(self, job_id: str) -> SyncJob:
        job = self._job_repo.get_job(job_id)
        if job is None:
            raise LookupError(f"Sync job '{job_id}' was not found.")

        payload = {
            "source": "syncflow.api",
            "job_id": job.job_id,
            "upload_id": job.upload_id,
            "s3_bucket": self._bucket_name,
            "s3_key": job.stored_filename,
        }

        try:
            response = self._sqs.send_message(
                QueueUrl=self._queue_url,
                MessageBody=json.dumps(payload),
            )
            self._logger.info(
                "Enqueued SQS sync job job_id=%s message_id=%s",
                job.job_id,
                response.get("MessageId"),
            )
            return job
        except Exception:
            self._logger.exception("Failed to enqueue SQS message for job_id=%s", job.job_id)
            job.status = "failed"
            job.completed_at = utc_now_iso()
            job.error_summary = "Failed to enqueue synchronization job to Amazon SQS."
            self._job_repo.update_job(job)
            self._job_repo.mark_upload_status(job.upload_id, "failed")
            raise
