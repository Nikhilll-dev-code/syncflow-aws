"""Unit tests for CSV reading and customer row validation."""

from __future__ import annotations

import io

import pytest

from backend.models.schemas import ParsedRow
from backend.services.csv_reader import CSVSourceReader, FileValidationError
from backend.services.validator import validate_customer_row


def test_valid_complete_row_passes():
    row = ParsedRow(
        row_number=1,
        data={
            "customer_id": " C101 ",
            "name": " Rahul ",
            "email": "rahul@example.com ",
            "phone": " 9876543210 ",
            "city": " Hyderabad ",
            "updated_at": "2026-12-20T10:00:00Z",
        },
    )
    item, reason = validate_customer_row(row)
    assert reason is None
    assert item is not None
    assert item.customer_id == "C101"
    assert item.name == "Rahul"
    assert item.phone == "9876543210"
    assert item.updated_at_iso == "2026-12-20T10:00:00Z"


def test_optional_phone_can_be_empty():
    row = ParsedRow(
        row_number=1,
        data={
            "customer_id": "C104",
            "name": "Meera",
            "email": "meera@example.com",
            "phone": "",
            "city": "Pune",
            "updated_at": "2026-12-20T13:00:00+00:00",
        },
    )
    item, reason = validate_customer_row(row)
    assert reason is None
    assert item is not None
    assert item.phone == ""
    assert item.updated_at_iso == "2026-12-20T13:00:00Z"


@pytest.mark.parametrize(
    "field,bad_value,expected_fragment",
    [
        ("customer_id", "   ", "customer_id is required"),
        ("name", "", "name is required"),
        ("email", "not-an-email", "email format is invalid"),
        ("city", "  ", "city is required"),
        ("updated_at", "", "updated_at is required"),
        ("updated_at", "2026-12-20", "ISO-8601"),
        ("updated_at", "not-a-timestamp", "ISO-8601"),
    ],
)
def test_invalid_row_fields_fail(field: str, bad_value: str, expected_fragment: str):
    data = {
        "customer_id": "C200",
        "name": "Asha",
        "email": "asha@example.com",
        "phone": "9999999999",
        "city": "Kochi",
        "updated_at": "2026-12-20T10:00:00Z",
    }
    data[field] = bad_value
    item, reason = validate_customer_row(ParsedRow(row_number=1, data=data))
    assert item is None
    assert reason is not None
    assert expected_fragment in reason


def test_csv_header_normalization_and_utf8_bom():
    csv_text = (
        "\ufeff Customer_ID , NAME , Email , Phone , City , Updated_At \n"
        "C101,Rahul,rahul@example.com,9876543210,Hyderabad,2026-12-20T10:00:00Z\n"
    )
    rows = CSVSourceReader().read_rows(io.StringIO(csv_text))
    assert len(rows) == 1
    assert rows[0].data["customer_id"] == "C101"
    assert rows[0].data["updated_at"] == "2026-12-20T10:00:00Z"


def test_missing_required_headers_fail_at_file_level():
    csv_text = "customer_id,name,email,city\nC101,Rahul,rahul@example.com,Hyderabad\n"
    with pytest.raises(FileValidationError, match="Missing required CSV column"):
        CSVSourceReader().read_rows(io.StringIO(csv_text))


def test_duplicate_headers_fail_cleanly():
    csv_text = (
        "customer_id,name,email,email,city,updated_at\n"
        "C101,Rahul,a@b.com,c@d.com,Hyderabad,2026-12-20T10:00:00Z\n"
    )
    with pytest.raises(FileValidationError, match="duplicate column"):
        CSVSourceReader().read_rows(io.StringIO(csv_text))


def test_empty_csv_fails_cleanly():
    with pytest.raises(FileValidationError, match="empty"):
        CSVSourceReader().read_rows(io.StringIO(""))

    header_only = "customer_id,name,email,phone,city,updated_at\n"
    with pytest.raises(FileValidationError, match="no data rows"):
        CSVSourceReader().read_rows(io.StringIO(header_only))
