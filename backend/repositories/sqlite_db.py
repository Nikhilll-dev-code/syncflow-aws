"""SQLite connection management and schema initialization."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS uploads (
    upload_id TEXT PRIMARY KEY,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT,
    city TEXT NOT NULL,
    source_updated_at TEXT NOT NULL,
    synced_at TEXT NOT NULL,
    source_file TEXT NOT NULL DEFAULT '',
    sync_job_id TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sync_jobs (
    job_id TEXT PRIMARY KEY,
    upload_id TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    total_rows INTEGER NOT NULL DEFAULT 0,
    inserted_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    unchanged_count INTEGER NOT NULL DEFAULT 0,
    stale_count INTEGER NOT NULL DEFAULT 0,
    invalid_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_row_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    row_number INTEGER NOT NULL,
    customer_id TEXT,
    outcome TEXT NOT NULL,
    reason TEXT,
    row_preview TEXT,
    FOREIGN KEY (job_id) REFERENCES sync_jobs(job_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_customers_name ON customers(name);
CREATE INDEX IF NOT EXISTS idx_customers_email ON customers(email);
CREATE INDEX IF NOT EXISTS idx_customers_city ON customers(city);
CREATE INDEX IF NOT EXISTS idx_customers_synced_at ON customers(synced_at DESC);
CREATE INDEX IF NOT EXISTS idx_sync_jobs_created_at ON sync_jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sync_jobs_status ON sync_jobs(status);
CREATE INDEX IF NOT EXISTS idx_sync_row_results_job_id ON sync_row_results(job_id);
CREATE INDEX IF NOT EXISTS idx_sync_row_results_outcome ON sync_row_results(outcome);
"""


def init_db(database_path: Path) -> None:
    """Create parent directory if needed and ensure all SyncFlow tables/columns exist."""
    db_path = Path(database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Lightweight forward-compatible column migration for pre-existing local DBs.
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(customers)").fetchall()}
        if "source_file" not in cols:
            conn.execute("ALTER TABLE customers ADD COLUMN source_file TEXT NOT NULL DEFAULT ''")
        if "sync_job_id" not in cols:
            conn.execute("ALTER TABLE customers ADD COLUMN sync_job_id TEXT NOT NULL DEFAULT ''")


@contextmanager
def get_connection(database_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a transactional SQLite connection with foreign keys enabled."""
    conn = sqlite3.connect(str(database_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
