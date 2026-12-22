"""SQLite adapter for destination customer records."""

from __future__ import annotations

from pathlib import Path

from backend.models.schemas import CustomerRecord
from backend.repositories.sqlite_db import get_connection


class SQLiteCustomerRepository:
    """Persists and queries destination customer records in SQLite."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = Path(database_path)

    def get_by_id(self, customer_id: str) -> CustomerRecord | None:
        with get_connection(self._database_path) as conn:
            row = conn.execute(
                """
                SELECT customer_id, name, email, phone, city,
                       source_updated_at, synced_at, source_file, sync_job_id
                FROM customers
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_customer(row)

    def upsert(self, record: CustomerRecord) -> None:
        with get_connection(self._database_path) as conn:
            conn.execute(
                """
                INSERT INTO customers (
                    customer_id, name, email, phone, city,
                    source_updated_at, synced_at, source_file, sync_job_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(customer_id) DO UPDATE SET
                    name = excluded.name,
                    email = excluded.email,
                    phone = excluded.phone,
                    city = excluded.city,
                    source_updated_at = excluded.source_updated_at,
                    synced_at = excluded.synced_at,
                    source_file = excluded.source_file,
                    sync_job_id = excluded.sync_job_id
                """,
                (
                    record.customer_id,
                    record.name,
                    record.email,
                    record.phone,
                    record.city,
                    record.source_updated_at,
                    record.synced_at,
                    record.source_file,
                    record.sync_job_id,
                ),
            )

    def list_customers(
        self, query: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[CustomerRecord], int]:
        offset = (page - 1) * page_size
        clean_query = query.strip()

        with get_connection(self._database_path) as conn:
            if clean_query:
                like_term = f"%{clean_query}%"
                total = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM customers
                    WHERE customer_id LIKE ?
                       OR name LIKE ?
                       OR email LIKE ?
                       OR city LIKE ?
                    """,
                    (like_term, like_term, like_term, like_term),
                ).fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT customer_id, name, email, phone, city,
                           source_updated_at, synced_at, source_file, sync_job_id
                    FROM customers
                    WHERE customer_id LIKE ?
                       OR name LIKE ?
                       OR email LIKE ?
                       OR city LIKE ?
                    ORDER BY customer_id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (like_term, like_term, like_term, like_term, page_size, offset),
                ).fetchall()
            else:
                total = conn.execute("SELECT COUNT(*) AS cnt FROM customers").fetchone()["cnt"]
                rows = conn.execute(
                    """
                    SELECT customer_id, name, email, phone, city,
                           source_updated_at, synced_at, source_file, sync_job_id
                    FROM customers
                    ORDER BY customer_id ASC
                    LIMIT ? OFFSET ?
                    """,
                    (page_size, offset),
                ).fetchall()

        return [_row_to_customer(row) for row in rows], int(total)

    def list_recent_customers(self, limit: int = 5) -> list[CustomerRecord]:
        with get_connection(self._database_path) as conn:
            rows = conn.execute(
                """
                SELECT customer_id, name, email, phone, city,
                       source_updated_at, synced_at, source_file, sync_job_id
                FROM customers
                ORDER BY synced_at DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [_row_to_customer(row) for row in rows]

    def count_customers(self) -> int:
        with get_connection(self._database_path) as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM customers").fetchone()
        return int(row["cnt"])


def _row_to_customer(row) -> CustomerRecord:
    return CustomerRecord(
        customer_id=row["customer_id"],
        name=row["name"],
        email=row["email"],
        phone=row["phone"] or "",
        city=row["city"],
        source_updated_at=row["source_updated_at"],
        synced_at=row["synced_at"],
        source_file=row["source_file"] or "",
        sync_job_id=row["sync_job_id"] or "",
    )
