"""Shared adapter port definitions for Local and AWS environments."""

from __future__ import annotations

from backend.repositories.interfaces import (
    CustomerRepository,
    JobDispatcher,
    JobRepository,
    NotificationService,
)
from backend.storage.interfaces import FileStorage, StoredFile

__all__ = [
    "CustomerRepository",
    "FileStorage",
    "JobDispatcher",
    "JobRepository",
    "NotificationService",
    "StoredFile",
]
