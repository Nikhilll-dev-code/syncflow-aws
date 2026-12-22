"""Notification adapters for Local logging and Amazon SNS."""

from __future__ import annotations

import json
import logging

import boto3

from backend.models.schemas import SyncJob


class LocalNotificationService:
    """Logs job completion locally."""

    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger

    def notify_job_finished(self, job: SyncJob) -> None:
        self._logger.info(
            "Notification [LOCAL]: job_id=%s status=%s inserted=%d updated=%d invalid=%d failed=%d",
            job.job_id,
            job.status,
            job.inserted_count,
            job.updated_count,
            job.invalid_count,
            job.failed_count,
        )


class SNSNotificationService:
    """Publishes sync job summaries to an Amazon SNS topic using IAM role credentials."""

    def __init__(
        self,
        topic_arn: str = "",
        region_name: str = "ap-south-1",
        sns_client=None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._topic_arn = topic_arn.strip()
        self._sns = (
            sns_client
            if sns_client is not None
            else (boto3.client("sns", region_name=region_name) if self._topic_arn else None)
        )
        self._logger = logger or logging.getLogger("syncflow.aws")

    def notify_job_finished(self, job: SyncJob) -> None:
        if not self._topic_arn or self._sns is None:
            self._logger.info(
                "SNS topic not configured; skipping publish for job_id=%s status=%s",
                job.job_id,
                job.status,
            )
            return

        subject = f"SyncFlow Job {job.status}: {job.original_filename}"[:100]
        message_payload = {
            "job_id": job.job_id,
            "original_filename": job.original_filename,
            "status": job.status,
            "total_rows": job.total_rows,
            "inserted_count": job.inserted_count,
            "updated_count": job.updated_count,
            "unchanged_count": job.unchanged_count,
            "stale_count": job.stale_count,
            "invalid_count": job.invalid_count,
            "failed_count": job.failed_count,
            "completed_at": job.completed_at,
            "error_summary": job.error_summary,
        }
        try:
            self._sns.publish(
                TopicArn=self._topic_arn,
                Subject=subject,
                Message=json.dumps(message_payload, indent=2),
            )
            self._logger.info("Published SNS notification for job_id=%s", job.job_id)
        except Exception:
            # Never fail a completed data sync solely because notification delivery failed.
            self._logger.exception("Failed to publish SNS notification for job_id=%s", job.job_id)
