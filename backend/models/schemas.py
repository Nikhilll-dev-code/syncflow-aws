"""Typed domain dataclasses shared across services and repository adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

RowOutcome = Literal["inserted", "updated", "unchanged", "stale", "invalid", "failed"]
JobStatus = Literal["queued", "processing", "completed", "completed_with_errors", "failed"]


@dataclass(frozen=True)
class CustomerInput:
    """Validated and normalized source customer record."""

    customer_id: str
    name: str
    email: str
    phone: str
    city: str
    updated_at: datetime
    updated_at_iso: str


@dataclass(frozen=True)
class CustomerRecord:
    """Persisted destination customer record."""

    customer_id: str
    name: str
    email: str
    phone: str
    city: str
    source_updated_at: str
    synced_at: str
    source_file: str = ""
    sync_job_id: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "customer_id": self.customer_id,
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "city": self.city,
            "source_updated_at": self.source_updated_at,
            "synced_at": self.synced_at,
            "source_file": self.source_file,
            "sync_job_id": self.sync_job_id,
        }


@dataclass(frozen=True)
class UploadRecord:
    """Metadata for a safely stored source upload."""

    upload_id: str
    original_filename: str
    stored_filename: str
    size_bytes: int
    status: str
    created_at: str

    def to_public_dict(self) -> dict[str, str | int]:
        """Serialize upload metadata without exposing internal storage paths."""
        return {
            "upload_id": self.upload_id,
            "original_filename": self.original_filename,
            "size_bytes": self.size_bytes,
            "status": self.status,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class SyncRowResult:
    """Row-level synchronization outcome."""

    row_number: int
    customer_id: str | None
    outcome: RowOutcome
    reason: str | None = None
    row_preview: str | None = None

    def to_dict(self) -> dict[str, str | int | None]:
        return {
            "row_number": self.row_number,
            "customer_id": self.customer_id,
            "outcome": self.outcome,
            "reason": self.reason,
            "row_preview": self.row_preview,
        }


@dataclass
class SyncJob:
    """Persisted synchronization job summary and counters."""

    job_id: str
    upload_id: str
    original_filename: str
    stored_filename: str
    status: str
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
    total_rows: int = 0
    inserted_count: int = 0
    updated_count: int = 0
    unchanged_count: int = 0
    stale_count: int = 0
    invalid_count: int = 0
    failed_count: int = 0
    error_summary: str | None = None

    def to_public_dict(self) -> dict[str, str | int | None]:
        """Serialize job metadata without exposing internal storage filenames."""
        return {
            "job_id": self.job_id,
            "upload_id": self.upload_id,
            "original_filename": self.original_filename,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "total_rows": self.total_rows,
            "inserted_count": self.inserted_count,
            "updated_count": self.updated_count,
            "unchanged_count": self.unchanged_count,
            "stale_count": self.stale_count,
            "invalid_count": self.invalid_count,
            "failed_count": self.failed_count,
            "error_summary": self.error_summary,
        }


@dataclass(frozen=True)
class ParsedRow:
    """Raw row read from a modular source reader."""

    row_number: int
    data: dict[str, str]
    malformed_reason: str | None = None
    raw_preview: str = ""
    warnings: list[str] = field(default_factory=list)
