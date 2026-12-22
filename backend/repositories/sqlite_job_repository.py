"""SQLite adapter for uploads, sync jobs, and row-level outcomes."""

from __future__ import annotations

from pathlib import Path

from backend.models.schemas import SyncJob, SyncRowResult, UploadRecord
from backend.repositories.sqlite_db import get_connection


class SQLiteJobRepository:
    """Persists and queries upload records, sync jobs, and row results in SQLite."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = Path(database_path)

    def create_upload(self, upload: UploadRecord) -> None:
        with get_connection(self._database_path) as conn:
            conn.execute(
                """
                INSERT INTO uploads (
                    upload_id, original_filename, stored_filename, size_bytes, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    upload.upload_id,
                    upload.original_filename,
                    upload.stored_filename,
                    upload.size_bytes,
                    upload.status,
                    upload.created_at,
                ),
            )

    def get_upload(self, upload_id: str) -> UploadRecord | None:
        with get_connection(self._database_path) as conn:
            row = conn.execute(
                """
                SELECT upload_id, original_filename, stored_filename, size_bytes, status, created_at
                FROM uploads
                WHERE upload_id = ?
                """,
                (upload_id,),
            ).fetchone()
        if row is None:
            return None
        return UploadRecord(
            upload_id=row["upload_id"],
            original_filename=row["original_filename"],
            stored_filename=row["stored_filename"],
            size_bytes=int(row["size_bytes"]),
            status=row["status"],
            created_at=row["created_at"],
        )

    def try_claim_upload(self, upload_id: str) -> bool:
        with get_connection(self._database_path) as conn:
            cursor = conn.execute(
                """
                UPDATE uploads
                SET status = 'processing'
                WHERE upload_id = ? AND status = 'uploaded'
                """,
                (upload_id,),
            )
            return cursor.rowcount == 1

    def mark_upload_status(self, upload_id: str, status: str) -> None:
        with get_connection(self._database_path) as conn:
            conn.execute(
                "UPDATE uploads SET status = ? WHERE upload_id = ?",
                (status, upload_id),
            )

    def create_job(self, job: SyncJob) -> None:
        with get_connection(self._database_path) as conn:
            conn.execute(
                """
                INSERT INTO sync_jobs (
                    job_id, upload_id, original_filename, stored_filename, status,
                    started_at, completed_at, total_rows, inserted_count, updated_count,
                    unchanged_count, stale_count, invalid_count, failed_count,
                    error_summary, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.job_id,
                    job.upload_id,
                    job.original_filename,
                    job.stored_filename,
                    job.status,
                    job.started_at,
                    job.completed_at,
                    job.total_rows,
                    job.inserted_count,
                    job.updated_count,
                    job.unchanged_count,
                    job.stale_count,
                    job.invalid_count,
                    job.failed_count,
                    job.error_summary,
                    job.created_at,
                ),
            )

    def try_claim_job(self, job_id: str, started_at: str) -> bool:
        with get_connection(self._database_path) as conn:
            cursor = conn.execute(
                """
                UPDATE sync_jobs
                SET status = 'processing', started_at = ?
                WHERE job_id = ? AND status = 'queued'
                """,
                (started_at, job_id),
            )
            return cursor.rowcount == 1

    def update_job(self, job: SyncJob) -> None:
        with get_connection(self._database_path) as conn:
            conn.execute(
                """
                UPDATE sync_jobs
                SET status = ?,
                    started_at = ?,
                    completed_at = ?,
                    total_rows = ?,
                    inserted_count = ?,
                    updated_count = ?,
                    unchanged_count = ?,
                    stale_count = ?,
                    invalid_count = ?,
                    failed_count = ?,
                    error_summary = ?
                WHERE job_id = ?
                """,
                (
                    job.status,
                    job.started_at,
                    job.completed_at,
                    job.total_rows,
                    job.inserted_count,
                    job.updated_count,
                    job.unchanged_count,
                    job.stale_count,
                    job.invalid_count,
                    job.failed_count,
                    job.error_summary,
                    job.job_id,
                ),
            )

    def get_job(self, job_id: str) -> SyncJob | None:
        with get_connection(self._database_path) as conn:
            row = conn.execute(
                """
                SELECT job_id, upload_id, original_filename, stored_filename, status,
                       started_at, completed_at, total_rows, inserted_count, updated_count,
                       unchanged_count, stale_count, invalid_count, failed_count,
                       error_summary, created_at
                FROM sync_jobs
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_job(row)

    def list_jobs(
        self, status: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[SyncJob], int]:
        offset = (page - 1) * page_size
        clean_status = status.strip()

        with get_connection(self._database_path) as conn:
            if clean_status:
                total = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM sync_jobs WHERE status = ?",
                    (clean_status,),
                ).fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT job_id, upload_id, original_filename, stored_filename, status,
                           started_at, completed_at, total_rows, inserted_count, updated_count,
                           unchanged_count, stale_count, invalid_count, failed_count,
                           error_summary, created_at
                    FROM sync_jobs
                    WHERE status = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ? OFFSET ?
                    """,
                    (clean_status, page_size, offset),
                ).fetchall()
            else:
                total = conn.execute("SELECT COUNT(*) AS cnt FROM sync_jobs").fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT job_id, upload_id, original_filename, stored_filename, status,
                           started_at, completed_at, total_rows, inserted_count, updated_count,
                           unchanged_count, stale_count, invalid_count, failed_count,
                           error_summary, created_at
                    FROM sync_jobs
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ? OFFSET ?
                    """,
                    (page_size, offset),
                ).fetchall()

        return [_row_to_job(row) for row in rows], int(total)

    def add_row_results(self, job_id: str, results: list[SyncRowResult]) -> None:
        if not results:
            return
        with get_connection(self._database_path) as conn:
            conn.executemany(
                """
                INSERT INTO sync_row_results (
                    job_id, row_number, customer_id, outcome, reason, row_preview
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        job_id,
                        r.row_number,
                        r.customer_id,
                        r.outcome,
                        r.reason,
                        r.row_preview,
                    )
                    for r in results
                ],
            )

    def list_job_rows(
        self, job_id: str, outcome: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[SyncRowResult], int]:
        offset = (page - 1) * page_size
        clean_outcome = outcome.strip()

        with get_connection(self._database_path) as conn:
            if clean_outcome:
                total = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM sync_row_results WHERE job_id = ? AND outcome = ?",
                    (job_id, clean_outcome),
                ).fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT row_number, customer_id, outcome, reason, row_preview
                    FROM sync_row_results
                    WHERE job_id = ? AND outcome = ?
                    ORDER BY row_number ASC, id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (job_id, clean_outcome, page_size, offset),
                ).fetchall()
            else:
                total = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM sync_row_results WHERE job_id = ?",
                    (job_id,),
                ).fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT row_number, customer_id, outcome, reason, row_preview
                    FROM sync_row_results
                    WHERE job_id = ?
                    ORDER BY row_number ASC, id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (job_id, page_size, offset),
                ).fetchall()

        return [
            SyncRowResult(
                row_number=int(row["row_number"]),
                customer_id=row["customer_id"],
                outcome=row["outcome"],
                reason=row["reason"],
                row_preview=row["row_preview"],
            )
            for row in rows
        ], int(total)

    def list_errors(
        self, job_id: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[dict[str, str | int | None]], int]:
        offset = (page - 1) * page_size
        clean_job_id = job_id.strip()

        with get_connection(self._database_path) as conn:
            if clean_job_id:
                total = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM sync_row_results
                    WHERE outcome IN ('invalid', 'failed') AND job_id = ?
                    """,
                    (clean_job_id,),
                ).fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT r.job_id, j.original_filename, j.created_at,
                           r.row_number, r.customer_id, r.outcome, r.reason, r.row_preview
                    FROM sync_row_results r
                    JOIN sync_jobs j ON j.job_id = r.job_id
                    WHERE r.outcome IN ('invalid', 'failed') AND r.job_id = ?
                    ORDER BY j.created_at DESC, r.row_number ASC
                    LIMIT ? OFFSET ?
                    """,
                    (clean_job_id, page_size, offset),
                ).fetchall()
            else:
                total = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM sync_row_results
                    WHERE outcome IN ('invalid', 'failed')
                    """
                ).fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT r.job_id, j.original_filename, j.created_at,
                           r.row_number, r.customer_id, r.outcome, r.reason, r.row_preview
                    FROM sync_row_results r
                    JOIN sync_jobs j ON j.job_id = r.job_id
                    WHERE r.outcome IN ('invalid', 'failed')
                    ORDER BY j.created_at DESC, r.row_number ASC
                    LIMIT ? OFFSET ?
                    """,
                    (page_size, offset),
                ).fetchall()

        return [
            {
                "job_id": row["job_id"],
                "original_filename": row["original_filename"],
                "job_created_at": row["created_at"],
                "row_number": int(row["row_number"]),
                "customer_id": row["customer_id"],
                "outcome": row["outcome"],
                "reason": row["reason"],
                "row_preview": row["row_preview"],
            }
            for row in rows
        ], int(total)

    def get_job_aggregates(self) -> dict[str, int]:
        with get_connection(self._database_path) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_jobs,
                    COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_jobs,
                    COALESCE(SUM(CASE WHEN status = 'completed_with_errors' THEN 1 ELSE 0 END), 0) AS jobs_with_errors,
                    COALESCE(SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_jobs,
                    COALESCE(SUM(inserted_count), 0) AS total_inserted,
                    COALESCE(SUM(updated_count), 0) AS total_updated,
                    COALESCE(SUM(invalid_count), 0) AS total_invalid,
                    COALESCE(SUM(failed_count), 0) AS total_failed
                FROM sync_jobs
                """
            ).fetchone()
        return {
            "total_jobs": int(row["total_jobs"]),
            "completed_jobs": int(row["completed_jobs"]),
            "jobs_with_errors": int(row["jobs_with_errors"]),
            "failed_jobs": int(row["failed_jobs"]),
            "total_inserted": int(row["total_inserted"]),
            "total_updated": int(row["total_updated"]),
            "total_invalid": int(row["total_invalid"]),
            "total_failed": int(row["total_failed"]),
        }


def _row_to_job(row) -> SyncJob:
    return SyncJob(
        job_id=row["job_id"],
        upload_id=row["upload_id"],
        original_filename=row["original_filename"],
        stored_filename=row["stored_filename"],
        status=row["status"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        total_rows=int(row["total_rows"]),
        inserted_count=int(row["inserted_count"]),
        updated_count=int(row["updated_count"]),
        unchanged_count=int(row["unchanged_count"]),
        stale_count=int(row["stale_count"]),
        invalid_count=int(row["invalid_count"]),
        failed_count=int(row["failed_count"]),
        error_summary=row["error_summary"],
        created_at=row["created_at"],
    )
