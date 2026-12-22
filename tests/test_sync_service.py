"""Unit and acceptance tests for the SyncService synchronization engine."""

from __future__ import annotations

import io
import logging
import uuid
from pathlib import Path

from backend.models.schemas import UploadRecord
from backend.repositories.sqlite_customer_repository import SQLiteCustomerRepository
from backend.repositories.sqlite_db import init_db
from backend.repositories.sqlite_job_repository import SQLiteJobRepository
from backend.services.csv_reader import CSVSourceReader
from backend.services.local_adapters import LocalNotificationService
from backend.services.sync_service import SyncService
from backend.storage.local_file_storage import LocalFileStorage
from backend.utils.time_utils import utc_now_iso


def _build_sync_harness(tmp_path: Path):
    db_path = tmp_path / "sync.db"
    init_db(db_path)
    storage = LocalFileStorage(tmp_path / "uploads")
    customer_repo = SQLiteCustomerRepository(db_path)
    job_repo = SQLiteJobRepository(db_path)
    logger = logging.getLogger("syncflow.test")
    service = SyncService(
        file_storage=storage,
        customer_repo=customer_repo,
        job_repo=job_repo,
        source_reader=CSVSourceReader(),
        notification_service=LocalNotificationService(logger),
        logger=logger,
    )
    return service, storage, customer_repo, job_repo


def _run_csv_sync(service: SyncService, storage: LocalFileStorage, job_repo: SQLiteJobRepository, csv_content: str, filename: str = "batch.csv"):
    stored = storage.save_upload(io.BytesIO(csv_content.encode("utf-8")), filename)
    upload = UploadRecord(
        upload_id=str(uuid.uuid4()),
        original_filename=filename,
        stored_filename=stored.stored_filename,
        size_bytes=stored.size_bytes,
        status="uploaded",
        created_at=utc_now_iso(),
    )
    job_repo.create_upload(upload)
    job = service.create_queued_job(upload.upload_id)
    return service.execute_job(job.job_id)


def _assert_counts_reconcile(job, job_repo: SQLiteJobRepository):
    total_outcomes = (
        job.inserted_count
        + job.updated_count
        + job.unchanged_count
        + job.stale_count
        + job.invalid_count
        + job.failed_count
    )
    assert job.total_rows == total_outcomes
    rows, total = job_repo.list_job_rows(job.job_id, page=1, page_size=200)
    assert total == job.total_rows
    assert len(rows) == job.total_rows


def test_insert_update_unchanged_stale_conflict_and_idempotency(tmp_path: Path):
    service, storage, customer_repo, job_repo = _build_sync_harness(tmp_path)

    # Initial batch: 2 new customers
    csv_1 = (
        "customer_id,name,email,phone,city,updated_at\n"
        "C101,Rahul,rahul@example.com,9876543210,Hyderabad,2026-12-20T10:00:00Z\n"
        "C102,Priya,priya@example.com,9876543211,Chennai,2026-12-20T11:00:00Z\n"
    )
    job1 = _run_csv_sync(service, storage, job_repo, csv_1, "initial.csv")
    assert job1.status == "completed"
    assert job1.inserted_count == 2
    assert customer_repo.count_customers() == 2
    _assert_counts_reconcile(job1, job_repo)

    # Reprocessing same file creates no duplicates and marks unchanged
    job2 = _run_csv_sync(service, storage, job_repo, csv_1, "replay.csv")
    assert job2.status == "completed"
    assert job2.unchanged_count == 2
    assert customer_repo.count_customers() == 2
    _assert_counts_reconcile(job2, job_repo)

    # Second batch testing update, stale, conflict (same timestamp diff data), invalid row, and valid follow-up
    csv_2 = (
        "customer_id,name,email,phone,city,updated_at\n"
        "C101,Rahul Updated,rahul@example.com,9876543210,Bengaluru,2026-12-20T12:00:00Z\n"
        "C102,Priya Old,priya@example.com,9876543211,Madurai,2026-12-20T09:00:00Z\n"
        "C103,Invalid Email,bad-email,9000000000,Delhi,2026-12-20T10:00:00Z\n"
        "C104,Meera,meera@example.com,,Pune,2026-12-20T13:00:00Z\n"
    )
    job3 = _run_csv_sync(service, storage, job_repo, csv_2, "delta.csv")
    assert job3.status == "completed_with_errors"
    assert job3.updated_count == 1
    assert job3.stale_count == 1
    assert job3.invalid_count == 1
    assert job3.inserted_count == 1
    _assert_counts_reconcile(job3, job_repo)

    # Verify C101 updated, C102 NOT overwritten by stale record
    c101 = customer_repo.get_by_id("C101")
    c102 = customer_repo.get_by_id("C102")
    assert c101 is not None and c101.city == "Bengaluru"
    assert c102 is not None and c102.city == "Chennai"

    # Conflict policy: same timestamp as stored C102, differing values -> invalid, no overwrite
    csv_conflict = (
        "customer_id,name,email,phone,city,updated_at\n"
        "C102,Priya Conflict,priya@example.com,9876543211,Coimbatore,2026-12-20T11:00:00Z\n"
    )
    job4 = _run_csv_sync(service, storage, job_repo, csv_conflict, "conflict.csv")
    assert job4.status == "completed_with_errors"
    assert job4.invalid_count == 1
    assert customer_repo.get_by_id("C102").city == "Chennai"
    _assert_counts_reconcile(job4, job_repo)


def test_duplicate_customer_ids_in_same_file(tmp_path: Path):
    service, storage, customer_repo, job_repo = _build_sync_harness(tmp_path)

    csv_dupes = (
        "customer_id,name,email,phone,city,updated_at\n"
        "C301,First Older,f@example.com,,Pune,2026-12-20T08:00:00Z\n"
        "C301,Second Newest,f@example.com,,Mumbai,2026-12-20T12:00:00Z\n"
        "C302,Tie First,t1@example.com,,Delhi,2026-12-20T10:00:00Z\n"
        "C302,Tie Last,t2@example.com,,Jaipur,2026-12-20T10:00:00Z\n"
    )
    job = _run_csv_sync(service, storage, job_repo, csv_dupes, "dupes.csv")
    assert job.status == "completed"
    assert job.inserted_count == 2
    assert job.stale_count == 2
    assert job.error_summary is not None and "tie warning" in job.error_summary
    assert customer_repo.get_by_id("C301").city == "Mumbai"
    assert customer_repo.get_by_id("C302").city == "Jaipur"
    _assert_counts_reconcile(job, job_repo)


def test_unexpected_row_persistence_error_isolated(tmp_path: Path):
    service, storage, customer_repo, job_repo = _build_sync_harness(tmp_path)
    original_upsert = customer_repo.upsert

    def failing_upsert(record):
        if record.customer_id == "C999":
            raise RuntimeError("Simulated disk I/O failure")
        original_upsert(record)

    customer_repo.upsert = failing_upsert  # type: ignore[method-assign]

    csv_text = (
        "customer_id,name,email,phone,city,updated_at\n"
        "C998,Safe Row,safe@example.com,,Goa,2026-12-20T10:00:00Z\n"
        "C999,Failing Row,fail@example.com,,Goa,2026-12-20T10:00:00Z\n"
        "C1000,After Fail,after@example.com,,Goa,2026-12-20T10:00:00Z\n"
    )
    job = _run_csv_sync(service, storage, job_repo, csv_text, "failure.csv")
    assert job.status == "completed_with_errors"
    assert job.inserted_count == 2
    assert job.failed_count == 1
    assert customer_repo.get_by_id("C998") is not None
    assert customer_repo.get_by_id("C1000") is not None
    _assert_counts_reconcile(job, job_repo)


def test_acceptance_dataset_fixture(tmp_path: Path):
    """Run the documented acceptance mix after seeding baseline customers.csv."""
    service, storage, customer_repo, job_repo = _build_sync_harness(tmp_path)

    baseline_path = Path(__file__).resolve().parent.parent / "sample_data" / "customers.csv"
    baseline_job = _run_csv_sync(
        service, storage, job_repo, baseline_path.read_text(encoding="utf-8"), "customers.csv"
    )
    assert baseline_job.inserted_count == 5

    # Acceptance dataset expectations (9 rows):
    # - C101: newer timestamp -> updated (1)
    # - C102: older timestamp -> stale (1)
    # - C103: identical record & timestamp -> unchanged (1)
    # - C201, C202, C203: 3 new valid customers -> inserted (3)
    # - C204: invalid email -> invalid (1)
    # - (blank customer_id): missing required field -> invalid (1)
    # - C201 duplicate older row -> stale (1)
    acceptance_path = Path(__file__).resolve().parent.parent / "sample_data" / "acceptance_mix.csv"
    acc_job = _run_csv_sync(
        service, storage, job_repo, acceptance_path.read_text(encoding="utf-8"), "acceptance_mix.csv"
    )
    assert acc_job.status == "completed_with_errors"
    assert acc_job.total_rows == 9
    assert acc_job.inserted_count == 3
    assert acc_job.updated_count == 1
    assert acc_job.unchanged_count == 1
    assert acc_job.stale_count == 2
    assert acc_job.invalid_count == 2
    assert acc_job.failed_count == 0
    assert customer_repo.count_customers() == 8
    _assert_counts_reconcile(acc_job, job_repo)
