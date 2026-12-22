"""Abstract file storage boundary (LocalFileStorage now, S3FileStorage later)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import BinaryIO, Protocol, TextIO


@dataclass(frozen=True)
class StoredFile:
    """Metadata returned after storing an uploaded file."""

    stored_filename: str
    size_bytes: int


class FileStorage(Protocol):
    """Port for saving, opening, and deleting source files."""

    def save_upload(self, file_stream: BinaryIO, original_filename: str) -> StoredFile:
        """Persist an uploaded stream safely and return generated storage metadata."""

    def open_text(self, stored_filename: str, encoding: str = "utf-8-sig") -> TextIO:
        """Open a stored file as a decoded text stream."""

    def delete_file(self, stored_filename: str) -> None:
        """Remove a stored file if it exists."""
