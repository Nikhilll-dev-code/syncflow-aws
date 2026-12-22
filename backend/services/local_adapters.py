"""Backward-compatible re-exports of local dispatcher and notification adapters."""

from backend.adapters.job_dispatchers import LocalJobDispatcher
from backend.adapters.notifications import LocalNotificationService

__all__ = ["LocalJobDispatcher", "LocalNotificationService"]
