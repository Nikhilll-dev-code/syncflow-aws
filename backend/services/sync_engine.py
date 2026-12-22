"""Shared one-way synchronization engine, independent of local/AWS infrastructure."""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict

from backend.adapters.interfaces import (
    CustomerRepository,
    FileStorage,
    JobRepository,
    NotificationService,
)
from backend.models.schemas import (
    CustomerInput,
    CustomerRecord,
    ParsedRow,
    SyncJob,
    SyncRowResult,
    UploadRecord,
)
from backend.services.csv_reader import FileValidationError, SourceReader
from backend.services.validator import validate_customer_row
from backend.utils.time_utils import parse_iso_timestamp_utc, utc_now_iso


class UploadConflictError(RuntimeError):
    """Raised when attempting to start a duplicate sync for an already claimed upload."""


class UploadNotFoundError(LookupError):
    """Raised when an upload_id does not exist."""


class ConditionalWriteConflictError(RuntimeError):
    """Raised by repository adapters when an optimistic/timestamp condition fails."""


class SyncEngine:
    """Executes one-way customer synchronization jobs using abstract storage/repo ports."""

    def __init__(
        self,
        file_storage: FileStorage,
        customer_repo: CustomerRepository,
        job_repo: JobRepository,
        source_reader: SourceReader,
        notification_service: NotificationService,
        logger: logging.Logger,
    ) -> None:
        self._file_storage = file_storage
        self._customer_repo = customer_repo
        self._job_repo = job_repo
        self._source_reader = source_reader
        self._notification_service = notification_service
        self._logger = logger

    def create_queued_job(self, upload_id: str) -> SyncJob:
        """Validate upload availability, claim it atomically, and create a queued job."""
        upload: UploadRecord | None = self._job_repo.get_upload(upload_id)
        if upload is None:
            raise UploadNotFoundError(f"Upload '{upload_id}' was not found.")

        claimed = self._job_repo.try_claim_upload(upload_id)
        if not claimed:
            raise UploadConflictError(
                f"Upload '{upload_id}' has already been processed or is currently processing."
            )

        now_iso = utc_now_iso()
        job = SyncJob(
            job_id=str(uuid.uuid4()),
            upload_id=upload.upload_id,
            original_filename=upload.original_filename,
            stored_filename=upload.stored_filename,
            status="queued",
            created_at=now_iso,
        )
        self._job_repo.create_job(job)
        self._logger.info(
            "Created sync job job_id=%s upload_id=%s file=%s",
            job.job_id,
            job.upload_id,
            job.original_filename,
        )
        return job

    def execute_job(self, job_id: str) -> SyncJob:
        """Atomically claim a queued job and execute validation, dedup, and upserts.

        Duplicate invocations for a job already processing or finished are safely skipped.
        """
        job = self._job_repo.get_job(job_id)
        if job is None:
            raise LookupError(f"Sync job '{job_id}' was not found.")

        started_at = utc_now_iso()
        claimed = self._job_repo.try_claim_job(job_id, started_at=started_at)
        if not claimed:
            current_job = self._job_repo.get_job(job_id) or job
            self._logger.info(
                "Skipping duplicate execution for job_id=%s current_status=%s",
                job_id,
                current_job.status,
            )
            return current_job

        job.status = "processing"
        job.started_at = started_at
        self._logger.info("Started sync job job_id=%s file=%s", job.job_id, job.original_filename)

        try:
            with self._file_storage.open_text(job.stored_filename) as stream:
                parsed_rows = self._source_reader.read_rows(stream)
        except FileValidationError as exc:
            return self._fail_job(job, str(exc))
        except Exception:
            self._logger.exception("Unexpected error reading source file for job_id=%s", job.job_id)
            return self._fail_job(job, "Unexpected error while reading uploaded source file.")

        return self._process_rows(job, parsed_rows)

    def _process_rows(self, job: SyncJob, parsed_rows: list[ParsedRow]) -> SyncJob:
        job.total_rows = len(parsed_rows)

        validated: dict[int, CustomerInput] = {}
        invalid_reasons: dict[int, str] = {}
        previews: dict[int, str] = {}
        raw_customer_ids: dict[int, str | None] = {}

        for row in parsed_rows:
            previews[row.row_number] = row.raw_preview
            raw_cid = (row.data.get("customer_id") or "").strip() or None
            raw_customer_ids[row.row_number] = raw_cid

            valid_item, reason = validate_customer_row(row)
            if valid_item is not None:
                validated[row.row_number] = valid_item
            else:
                invalid_reasons[row.row_number] = reason or "Row failed validation"

        # Intra-file deduplication: newest timestamp wins; ties favor last row in file.
        by_customer: dict[str, list[tuple[int, CustomerInput]]] = defaultdict(list)
        for row_number, item in validated.items():
            by_customer[item.customer_id].append((row_number, item))

        winning_rows: dict[int, CustomerInput] = {}
        superseded_reasons: dict[int, str] = {}
        warnings: list[str] = []

        for cid, occurrences in by_customer.items():
            winner_row, winner_item = max(
                occurrences, key=lambda pair: (pair[1].updated_at, pair[0])
            )
            winning_rows[winner_row] = winner_item
            for occ_row, occ_item in occurrences:
                if occ_row == winner_row:
                    continue
                if occ_item.updated_at < winner_item.updated_at:
                    superseded_reasons[occ_row] = (
                        f"Superseded by newer row #{winner_row} for customer_id '{cid}' in same file"
                    )
                else:
                    superseded_reasons[occ_row] = (
                        f"Duplicate timestamp for customer_id '{cid}'; kept later row #{winner_row}"
                    )
                    warnings.append(
                        f"Duplicate timestamp tie for customer_id '{cid}' (kept row #{winner_row})"
                    )

        row_results: list[SyncRowResult] = []
        for row in parsed_rows:
            row_num = row.row_number
            preview = previews[row_num]

            if row_num in invalid_reasons:
                job.invalid_count += 1
                row_results.append(
                    SyncRowResult(
                        row_number=row_num,
                        customer_id=raw_customer_ids[row_num],
                        outcome="invalid",
                        reason=invalid_reasons[row_num],
                        row_preview=preview,
                    )
                )
                continue

            if row_num in superseded_reasons:
                job.stale_count += 1
                row_results.append(
                    SyncRowResult(
                        row_number=row_num,
                        customer_id=raw_customer_ids[row_num],
                        outcome="stale",
                        reason=superseded_reasons[row_num],
                        row_preview=preview,
                    )
                )
                continue

            item = winning_rows[row_num]
            result = self._sync_single_customer(job, item, row_num, preview)
            row_results.append(result)

        self._job_repo.add_row_results(job.job_id, row_results)

        job.completed_at = utc_now_iso()
        if job.invalid_count > 0 or job.failed_count > 0:
            job.status = "completed_with_errors"
        else:
            job.status = "completed"

        summary_parts: list[str] = []
        if job.invalid_count:
            summary_parts.append(f"{job.invalid_count} invalid row(s)")
        if job.failed_count:
            summary_parts.append(f"{job.failed_count} failed row(s)")
        if warnings:
            summary_parts.append(f"{len(warnings)} intra-file tie warning(s)")
        job.error_summary = "; ".join(summary_parts) if summary_parts else None

        self._job_repo.update_job(job)
        self._job_repo.mark_upload_status(job.upload_id, "synced")
        self._logger.info(
            "Finished sync job job_id=%s status=%s total=%d inserted=%d updated=%d unchanged=%d stale=%d invalid=%d failed=%d",
            job.job_id,
            job.status,
            job.total_rows,
            job.inserted_count,
            job.updated_count,
            job.unchanged_count,
            job.stale_count,
            job.invalid_count,
            job.failed_count,
        )
        self._notification_service.notify_job_finished(job)
        return job

    def _sync_single_customer(
        self, job: SyncJob, item: CustomerInput, row_number: int, preview: str
    ) -> SyncRowResult:
        try:
            existing = self._customer_repo.get_by_id(item.customer_id)
            if existing is None:
                candidate = CustomerRecord(
                    customer_id=item.customer_id,
                    name=item.name,
                    email=item.email,
                    phone=item.phone,
                    city=item.city,
                    source_updated_at=item.updated_at_iso,
                    synced_at=utc_now_iso(),
                    source_file=job.original_filename,
                    sync_job_id=job.job_id,
                )
                try:
                    self._customer_repo.upsert(candidate)
                except ConditionalWriteConflictError:
                    # Another worker inserted concurrently; re-evaluate deterministically.
                    existing = self._customer_repo.get_by_id(item.customer_id)
                    if existing is None:
                        raise
                    return self._compare_and_classify_existing(job, item, existing, row_number, preview)

                job.inserted_count += 1
                return SyncRowResult(
                    row_number=row_number,
                    customer_id=item.customer_id,
                    outcome="inserted",
                    reason="New customer inserted",
                    row_preview=preview,
                )

            return self._compare_and_classify_existing(job, item, existing, row_number, preview)
        except Exception:
            self._logger.exception(
                "Row persistence failure job_id=%s row_number=%d", job.job_id, row_number
            )
            job.failed_count += 1
            return SyncRowResult(
                row_number=row_number,
                customer_id=item.customer_id,
                outcome="failed",
                reason="Unexpected storage error while persisting record",
                row_preview=preview,
            )

    def _compare_and_classify_existing(
        self,
        job: SyncJob,
        item: CustomerInput,
        existing: CustomerRecord,
        row_number: int,
        preview: str,
    ) -> SyncRowResult:
        existing_dt = parse_iso_timestamp_utc(existing.source_updated_at)
        if item.updated_at < existing_dt:
            job.stale_count += 1
            return SyncRowResult(
                row_number=row_number,
                customer_id=item.customer_id,
                outcome="stale",
                reason=(
                    f"Incoming updated_at ({item.updated_at_iso}) is older than "
                    f"destination ({existing.source_updated_at})"
                ),
                row_preview=preview,
            )

        if item.updated_at == existing_dt:
            business_equal = (
                item.name == existing.name
                and item.email == existing.email
                and item.phone == existing.phone
                and item.city == existing.city
            )
            if business_equal:
                job.unchanged_count += 1
                return SyncRowResult(
                    row_number=row_number,
                    customer_id=item.customer_id,
                    outcome="unchanged",
                    reason="Record matches destination state",
                    row_preview=preview,
                )

            job.invalid_count += 1
            return SyncRowResult(
                row_number=row_number,
                customer_id=item.customer_id,
                outcome="invalid",
                reason="Conflicting values for the same customer_id and updated_at",
                row_preview=preview,
            )

        # Newer source timestamp -> authoritative one-way update
        candidate = CustomerRecord(
            customer_id=item.customer_id,
            name=item.name,
            email=item.email,
            phone=item.phone,
            city=item.city,
            source_updated_at=item.updated_at_iso,
            synced_at=utc_now_iso(),
            source_file=job.original_filename,
            sync_job_id=job.job_id,
        )
        try:
            self._customer_repo.upsert(candidate)
        except ConditionalWriteConflictError:
            latest_existing = self._customer_repo.get_by_id(item.customer_id)
            if latest_existing is not None:
                return self._compare_and_classify_existing(
                    job, item, latest_existing, row_number, preview
                )
            raise

        job.updated_count += 1
        return SyncRowResult(
            row_number=row_number,
            customer_id=item.customer_id,
            outcome="updated",
            reason=f"Updated from {existing.source_updated_at} to {item.updated_at_iso}",
            row_preview=preview,
        )

    def _fail_job(self, job: SyncJob, reason: str) -> SyncJob:
        job.status = "failed"
        job.completed_at = utc_now_iso()
        job.error_summary = reason
        self._job_repo.update_job(job)
        self._job_repo.mark_upload_status(job.upload_id, "failed")
        self._logger.warning("Failed sync job job_id=%s reason=%s", job.job_id, reason)
        self._notification_service.notify_job_finished(job)
        return job


# Backward-compatible alias preserved for existing imports/tests.
SyncService = SyncEngine
