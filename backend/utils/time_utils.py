"""UTC timestamp parsing, normalization, and formatting helpers."""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as ISO-8601 with Z suffix."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso_timestamp_utc(raw_value: str) -> datetime:
    """Parse an ISO-8601 datetime string and normalize it to timezone-aware UTC.

    Rejects blank strings and date-only strings (no time component).
    Naive datetimes with a time component are interpreted as UTC.
    """
    value = (raw_value or "").strip()
    if not value:
        raise ValueError("updated_at is required")

    if "T" not in value and "t" not in value and " " not in value:
        raise ValueError("updated_at must be a full ISO-8601 timestamp with date and time")

    normalized_input = value
    if normalized_input.endswith(("z", "Z")):
        normalized_input = normalized_input[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(normalized_input)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 timestamp: {value}") from exc

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_utc_iso(dt: datetime) -> str:
    """Format a timezone-aware datetime as a canonical UTC ISO-8601 string."""
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    if utc_dt.microsecond:
        return utc_dt.isoformat().replace("+00:00", "Z")
    return utc_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_to_epoch_ms(raw_value: str) -> int:
    """Convert an ISO-8601 timestamp to integer UTC epoch milliseconds for safe comparisons."""
    dt = parse_iso_timestamp_utc(raw_value)
    return int(round(dt.timestamp() * 1000))
