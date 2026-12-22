"""Modular source readers for SyncFlow (CSV now, extensible to JSON later)."""

from __future__ import annotations

import csv
import json
from typing import Protocol, TextIO

from backend.models.schemas import ParsedRow

REQUIRED_HEADERS = frozenset({"customer_id", "name", "email", "city", "updated_at"})
ALLOWED_HEADERS = frozenset({"customer_id", "name", "email", "phone", "city", "updated_at"})


class FileValidationError(ValueError):
    """Raised when a source file violates structural/header expectations."""


class SourceReader(Protocol):
    """Port for parsing a source file stream into normalized ParsedRow items."""

    def read_rows(self, text_stream: TextIO) -> list[ParsedRow]:
        """Read and structurally parse rows from a decoded text stream."""


class CSVSourceReader:
    """Reads customer CSV files using Python's built-in csv module."""

    def read_rows(self, text_stream: TextIO) -> list[ParsedRow]:
        try:
            reader = csv.reader(text_stream)
            raw_header = next(reader, None)
        except UnicodeDecodeError as exc:
            raise FileValidationError("File must be encoded as valid UTF-8 text.") from exc
        except csv.Error as exc:
            raise FileValidationError(f"Malformed CSV syntax: {exc}") from exc

        if raw_header is None or not any(cell.lstrip("\ufeff").strip() for cell in raw_header):
            raise FileValidationError("CSV file is empty or missing a header row.")

        headers = [
            (col.lstrip("\ufeff") if idx == 0 else col).strip().lower()
            for idx, col in enumerate(raw_header)
        ]
        if any(col == "" for col in headers):
            raise FileValidationError("CSV header contains an empty column name.")

        seen: set[str] = set()
        duplicates: list[str] = []
        for col in headers:
            if col in seen and col not in duplicates:
                duplicates.append(col)
            seen.add(col)
        if duplicates:
            raise FileValidationError(
                f"CSV header contains duplicate column(s): {', '.join(duplicates)}"
            )

        header_set = set(headers)
        missing = sorted(REQUIRED_HEADERS - header_set)
        if missing:
            raise FileValidationError(
                f"Missing required CSV column(s): {', '.join(missing)}"
            )

        unexpected = sorted(header_set - ALLOWED_HEADERS)
        if unexpected:
            raise FileValidationError(
                f"Unexpected CSV column(s): {', '.join(unexpected)}"
            )

        rows: list[ParsedRow] = []
        data_row_num = 0
        try:
            for raw_row in reader:
                # Skip trailing or completely empty physical lines.
                if not raw_row:
                    continue
                data_row_num += 1
                preview = _build_safe_preview(headers, raw_row)

                if len(raw_row) != len(headers):
                    partial_data: dict[str, str] = {}
                    for idx, col in enumerate(headers):
                        if idx < len(raw_row):
                            partial_data[col] = raw_row[idx]
                    rows.append(
                        ParsedRow(
                            row_number=data_row_num,
                            data=partial_data,
                            malformed_reason=(
                                f"Column count mismatch: expected {len(headers)}, got {len(raw_row)}"
                            ),
                            raw_preview=preview,
                        )
                    )
                    continue

                row_dict = {headers[i]: raw_row[i] for i in range(len(headers))}
                rows.append(
                    ParsedRow(
                        row_number=data_row_num,
                        data=row_dict,
                        raw_preview=preview,
                    )
                )
        except UnicodeDecodeError as exc:
            raise FileValidationError("File contains invalid UTF-8 bytes.") from exc
        except csv.Error as exc:
            raise FileValidationError(f"Malformed CSV row at record #{data_row_num + 1}: {exc}") from exc

        if not rows:
            raise FileValidationError("CSV file contains a header row but no data rows.")

        return rows


def _build_safe_preview(headers: list[str], raw_row: list[str], max_length: int = 200) -> str:
    """Create a bounded, sanitized row summary suitable for error reporting."""
    summary: dict[str, str] = {}
    for idx, col in enumerate(headers):
        val = raw_row[idx].replace("\r", " ").replace("\n", " ").strip() if idx < len(raw_row) else ""
        if len(val) > 48:
            val = val[:45] + "..."
        summary[col] = val
    rendered = json.dumps(summary, ensure_ascii=True)
    if len(rendered) > max_length:
        return rendered[: max_length - 3] + "..."
    return rendered
