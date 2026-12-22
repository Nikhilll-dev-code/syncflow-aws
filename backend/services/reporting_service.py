"""Reporting and query service for dashboard, records, jobs, and errors."""

from __future__ import annotations

from backend.models.schemas import CustomerRecord, SyncJob, SyncRowResult
from backend.repositories.interfaces import CustomerRepository, JobRepository


class ReportingService:
    """Read-only reporting queries backed by CustomerRepository and JobRepository."""

    def __init__(self, customer_repo: CustomerRepository, job_repo: JobRepository) -> None:
        self._customer_repo = customer_repo
        self._job_repo = job_repo

    def get_dashboard_summary(self, mode: str) -> dict:
        aggregates = self._job_repo.get_job_aggregates()
        recent_jobs, _ = self._job_repo.list_jobs(page=1, page_size=5)
        recent_records = self._customer_repo.list_recent_customers(limit=5)
        latest_job = recent_jobs[0].to_public_dict() if recent_jobs else None
        return {
            "mode": mode,
            "total_customers": self._customer_repo.count_customers(),
            "total_jobs": aggregates["total_jobs"],
            "completed_jobs": aggregates["completed_jobs"],
            "jobs_with_errors": aggregates["jobs_with_errors"],
            "failed_jobs": aggregates["failed_jobs"],
            "total_inserted": aggregates["total_inserted"],
            "total_updated": aggregates["total_updated"],
            "total_invalid": aggregates["total_invalid"],
            "total_failed": aggregates["total_failed"],
            "latest_job": latest_job,
            "recent_jobs": [job.to_public_dict() for job in recent_jobs],
            "recent_records": [rec.to_dict() for rec in recent_records],
        }

    def list_jobs(self, status: str = "", page: int = 1, page_size: int = 20) -> tuple[list[SyncJob], int]:
        return self._job_repo.list_jobs(status=status, page=page, page_size=page_size)

    def get_job(self, job_id: str) -> SyncJob | None:
        return self._job_repo.get_job(job_id)

    def list_job_rows(
        self, job_id: str, outcome: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[SyncRowResult], int]:
        return self._job_repo.list_job_rows(job_id=job_id, outcome=outcome, page=page, page_size=page_size)

    def list_records(
        self, query: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[CustomerRecord], int]:
        return self._customer_repo.list_customers(query=query, page=page, page_size=page_size)

    def list_errors(
        self, job_id: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[dict[str, str | int | None]], int]:
        return self._job_repo.list_errors(job_id=job_id, page=page, page_size=page_size)
