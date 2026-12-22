"""Row-level schema and business validation for customer records."""

from __future__ import annotations

import re

from backend.models.schemas import CustomerInput, ParsedRow
from backend.utils.time_utils import format_utc_iso, parse_iso_timestamp_utc

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_customer_row(parsed_row: ParsedRow) -> tuple[CustomerInput | None, str | None]:
    """Validate and normalize one parsed customer row.

    Returns (CustomerInput, None) if valid, or (None, reason) if invalid.
    """
    if parsed_row.malformed_reason:
        return None, parsed_row.malformed_reason

    raw = parsed_row.data
    customer_id = (raw.get("customer_id") or "").strip()
    name = (raw.get("name") or "").strip()
    email = (raw.get("email") or "").strip()
    phone = (raw.get("phone") or "").strip()
    city = (raw.get("city") or "").strip()
    updated_at_raw = (raw.get("updated_at") or "").strip()

    errors: list[str] = []

    if not customer_id:
        errors.append("customer_id is required")
    elif len(customer_id) > 64:
        errors.append("customer_id exceeds 64 characters")

    if not name:
        errors.append("name is required")
    elif len(name) > 200:
        errors.append("name exceeds 200 characters")

    if not email:
        errors.append("email is required")
    elif len(email) > 254 or not EMAIL_REGEX.match(email):
        errors.append("email format is invalid")

    if len(phone) > 40:
        errors.append("phone exceeds 40 characters")

    if not city:
        errors.append("city is required")
    elif len(city) > 120:
        errors.append("city exceeds 120 characters")

    parsed_dt = None
    if not updated_at_raw:
        errors.append("updated_at is required")
    else:
        try:
            parsed_dt = parse_iso_timestamp_utc(updated_at_raw)
        except ValueError as exc:
            errors.append(str(exc))

    if errors or parsed_dt is None:
        return None, "; ".join(errors)

    return (
        CustomerInput(
            customer_id=customer_id,
            name=name,
            email=email,
            phone=phone,
            city=city,
            updated_at=parsed_dt,
            updated_at_iso=format_utc_iso(parsed_dt),
        ),
        None,
    )
