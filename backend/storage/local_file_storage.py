"""Local filesystem implementation of FileStorage."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import BinaryIO, TextIO

from werkzeug.utils import secure_filename

from backend.storage.interfaces import StoredFile


class LocalFileStorage:
    """Stores uploaded files in a configured local directory using UUID filenames."""

    def __init__(self, upload_dir: Path) -> None:
        self._upload_dir = Path(upload_dir)
        self._upload_dir.mkdir(parents=True, exist_ok=True)

    def save_upload(self, file_stream: BinaryIO, original_filename: str) -> StoredFile:
        safe_original = secure_filename(original_filename) or "upload.csv"
        ext = Path(safe_original).suffix.lower() or ".csv"
        stored_filename = f"{uuid.uuid4().hex}{ext}"
        target_path = self._resolve_safe_path(stored_filename)

        file_stream.seek(0)
        total_bytes = 0
        with target_path.open("wb") as out_file:
            while True:
                chunk = file_stream.read(65536)
                if not chunk:
                    break
                out_file.write(chunk)
                total_bytes += len(chunk)

        return StoredFile(stored_filename=stored_filename, size_bytes=total_bytes)

    def open_text(self, stored_filename: str, encoding: str = "utf-8-sig") -> TextIO:
        target_path = self._resolve_safe_path(stored_filename)
        if not target_path.exists():
            raise FileNotFoundError("Stored upload file could not be found")
        return target_path.open("r", encoding=encoding, newline="")

    def delete_file(self, stored_filename: str) -> None:
        target_path = self._resolve_safe_path(stored_filename)
        if target_path.exists():
            target_path.unlink()

    def _resolve_safe_path(self, stored_filename: str) -> Path:
        # Prevent any path traversal even if metadata were tampered with.
        clean_name = Path(stored_filename).name
        if not clean_name or clean_name != stored_filename:
            raise ValueError("Invalid stored filename")
        resolved = (self._upload_dir / clean_name).resolve()
        if resolved.parent != self._upload_dir.resolve():
            raise ValueError("Resolved path escapes configured upload directory")
        return resolved
