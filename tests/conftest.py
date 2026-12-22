"""Shared pytest fixtures for SyncFlow tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import create_app


@pytest.fixture()
def app(tmp_path: Path):
    """Create an isolated Flask application backed by temporary SQLite and upload dirs."""
    test_app = create_app(
        {
            "APP_ENV": "testing",
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "test_syncflow.db"),
            "UPLOAD_DIR": str(tmp_path / "uploads"),
            "LOG_DIR": str(tmp_path / "logs"),
            "MAX_CONTENT_LENGTH": 1024,  # 1 KB limit for fast oversized upload tests
        }
    )
    return test_app


@pytest.fixture()
def client(app):
    """Flask test client for API and page integration tests."""
    return app.test_client()
