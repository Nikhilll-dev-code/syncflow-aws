"""Abstract repository, dispatcher, and notification boundaries for SyncFlow."""

from __future__ import annotations

from typing import Protocol

from backend.models.schemas import CustomerRecord, SyncJob, SyncRowResult, UploadRecord


class CustomerRepository(Protocol):
    """Port for destination customer persistence (SQLite now, DynamoDB in AWS)."""

    def get_by_id(self, customer_id: str) -> CustomerRecord | None:
        """Fetch one customer by stable business ID."""

    def upsert(self, record: CustomerRecord) -> None:
        """Insert or update a customer record idempotently."""

    def list_customers(
        self, query: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[CustomerRecord], int]:
        """Search and paginate destination customer records."""

    def list_recent_customers(self, limit: int = 5) -> list[CustomerRecord]:
        """Return most recently synchronized customer records."""

    def count_customers(self) -> int:
        """Return total number of persisted destination customer records."""


class JobRepository(Protocol):
    """Port for upload metadata, sync jobs, and row-level audit results."""

    def create_upload(self, upload: UploadRecord) -> None:
        """Persist upload metadata."""

    def get_upload(self, upload_id: str) -> UploadRecord | None:
        """Fetch upload metadata by ID."""

    def try_claim_upload(self, upload_id: str) -> bool:
        """Atomically transition an upload from 'uploaded' to 'processing'."""

    def mark_upload_status(self, upload_id: str, status: str) -> None:
        """Update upload lifecycle status."""

    def create_job(self, job: SyncJob) -> None:
        """Insert a new sync job record."""

    def try_claim_job(self, job_id: str, started_at: str) -> bool:
        """Atomically transition a job from 'queued' to 'processing'."""

    def update_job(self, job: SyncJob) -> None:
        """Update sync job status, timestamps, and metrics."""

    def get_job(self, job_id: str) -> SyncJob | None:
        """Retrieve a sync job by ID."""

    def list_jobs(
        self, status: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[SyncJob], int]:
        """List sync jobs ordered newest first with optional status filter."""

    def add_row_results(self, job_id: str, results: list[SyncRowResult]) -> None:
        """Persist row-level sync outcomes for a job."""

    def list_job_rows(
        self, job_id: str, outcome: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[SyncRowResult], int]:
        """List paginated row-level outcomes for a job."""

    def list_errors(
        self, job_id: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[dict[str, str | int | None]], int]:
        """List invalid and failed row outcomes across jobs or for one job."""

    def get_job_aggregates(self) -> dict[str, int]:
        """Return aggregate job metrics across all jobs."""


class JobDispatcher(Protocol):
    """Port for executing sync jobs (local inline now, SQS/Lambda in AWS)."""

    def dispatch(self, job_id: str) -> SyncJob:
        """Dispatch and execute (or enqueue) a sync job."""


class NotificationService(Protocol):
    """Port for sync completion notifications (local logger now, SNS in AWS)."""

    def notify_job_finished(self, job: SyncJob) -> None:
        """Emit a completion/failure notification for a finished sync job."""
