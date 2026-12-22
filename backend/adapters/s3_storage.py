"""Amazon S3 implementation of FileStorage (uses stdlib + boto3 only for Lambda compatibility)."""

from __future__ import annotations

import io
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, TextIO

import boto3
from botocore.exceptions import ClientError

from backend.adapters.interfaces import StoredFile

_UNSAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_filename(filename: str) -> str:
    base = Path(filename or "").name.strip()
    cleaned = _UNSAFE_CHARS_RE.sub("_", base).strip("._")
    return cleaned or "upload.csv"


class S3FileStorage:
    """Stores and reads uploaded source CSV files in Amazon S3 using IAM role credentials."""

    def __init__(
        self,
        bucket_name: str,
        prefix: str = "uploads/",
        region_name: str = "ap-south-1",
        s3_client=None,
    ) -> None:
        if not bucket_name:
            raise ValueError("S3 bucket_name is required for S3FileStorage.")
        self._bucket_name = bucket_name
        clean_prefix = prefix.strip("/")
        self._prefix = f"{clean_prefix}/" if clean_prefix else ""
        self._s3 = s3_client or boto3.client("s3", region_name=region_name)

    def build_dated_key(self, job_id: str, ext: str = ".csv", when: datetime | None = None) -> str:
        """Build an S3 key structured as uploads/YYYY/MM/DD/<job_id>.csv."""
        ts = (when or datetime.now(timezone.utc)).astimezone(timezone.utc)
        clean_ext = ext if ext.startswith(".") else f".{ext}"
        return f"{self._prefix}{ts:%Y/%m/%d}/{job_id}{clean_ext.lower()}"

    def save_upload(
        self,
        file_stream: BinaryIO,
        original_filename: str,
        *,
        object_key: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> StoredFile:
        safe_original = _sanitize_filename(original_filename)
        ext = Path(safe_original).suffix.lower() or ".csv"
        target_key = object_key or self.build_dated_key(uuid.uuid4().hex, ext=ext)

        file_stream.seek(0)
        payload = file_stream.read()
        size_bytes = len(payload)

        object_metadata = {"original_filename": safe_original}
        if metadata:
            for k, v in metadata.items():
                if v is not None:
                    object_metadata[str(k)] = str(v)

        self._s3.put_object(
            Bucket=self._bucket_name,
            Key=target_key,
            Body=payload,
            ContentType="text/csv",
            Metadata=object_metadata,
        )
        return StoredFile(stored_filename=target_key, size_bytes=size_bytes)

    def get_object_metadata(self, stored_filename: str) -> dict[str, str]:
        """Fetch S3 user metadata for an uploaded object."""
        try:
            response = self._s3.head_object(Bucket=self._bucket_name, Key=stored_filename)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"NoSuchKey", "404", "NotFound"}:
                raise FileNotFoundError("Stored upload file could not be found in S3.") from exc
            raise
        raw_meta = response.get("Metadata") or {}
        return {str(k).lower(): str(v) for k, v in raw_meta.items()}

    def open_text(self, stored_filename: str, encoding: str = "utf-8-sig") -> TextIO:
        try:
            response = self._s3.get_object(Bucket=self._bucket_name, Key=stored_filename)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"NoSuchKey", "404"}:
                raise FileNotFoundError("Stored upload file could not be found in S3.") from exc
            raise

        raw_bytes = response["Body"].read()
        return io.TextIOWrapper(io.BytesIO(raw_bytes), encoding=encoding, newline="")

    def delete_file(self, stored_filename: str) -> None:
        self._s3.delete_object(Bucket=self._bucket_name, Key=stored_filename)
