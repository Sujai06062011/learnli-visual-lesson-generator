"""Hold a chapter PDF that arrives in pieces.

The site host rejects one request larger than about 4.5 MB. A chapter is stored
here until every piece has arrived, then the job route reads it as one file.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from config import settings

CHUNK_LIMIT = 3_500_000
_UPLOAD_ID = re.compile(r"^up_[0-9a-f]{16}$")
_KEEP_SECONDS = 2 * 60 * 60


class UploadRejected(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def open_upload(upload_id: str, filename: str, size: int, grade: str, subject: str, strict_layout: str) -> None:
    _sweep()
    directory = _directory(upload_id)
    directory.mkdir(parents=True, exist_ok=False)
    _write_meta(
        directory,
        {
            "filename": filename,
            "size": size,
            "grade": grade,
            "subject": subject,
            "strict_layout": strict_layout,
        },
    )


def add_chunk(upload_id: str, index: int, payload: bytes) -> None:
    if index < 0 or index > 80:
        raise UploadRejected(422, "That piece of the PDF is out of range.")
    if len(payload) > CHUNK_LIMIT:
        raise UploadRejected(413, "That piece of the PDF is too large to send.")
    directory = _existing(upload_id)
    meta = _read_meta(directory)
    destination = directory / f"{index:04d}.part"
    previous = destination.stat().st_size if destination.exists() else 0
    incoming = sum(path.stat().st_size for path in directory.glob("*.part")) - previous + len(payload)
    if incoming > int(meta["size"]):
        raise UploadRejected(422, "The PDF pieces are larger than the file that was started.")
    destination.write_bytes(payload)


def finish_upload(upload_id: str) -> dict:
    directory = _existing(upload_id)
    meta = _read_meta(directory)
    parts = sorted(directory.glob("*.part"))
    indices = [int(path.stem) for path in parts]
    if indices != list(range(len(indices))):
        raise UploadRejected(422, "A piece of the PDF did not arrive. Choose the file again.")
    payload = b"".join(path.read_bytes() for path in parts)
    shutil.rmtree(directory, ignore_errors=True)
    if len(payload) != int(meta["size"]):
        raise UploadRejected(422, "The PDF did not arrive in full. Choose the file again.")
    meta["payload"] = payload
    return meta


def _directory(upload_id: str) -> Path:
    if not _UPLOAD_ID.match(upload_id):
        raise UploadRejected(404, "This upload expired. Choose the PDF again.")
    root = (settings.temp_work_dir / "uploads").resolve()
    path = (root / upload_id).resolve()
    if path.parent != root:
        raise UploadRejected(404, "This upload expired. Choose the PDF again.")
    return path


def _existing(upload_id: str) -> Path:
    directory = _directory(upload_id)
    if not directory.is_dir() or not (directory / "meta.json").is_file():
        raise UploadRejected(404, "This upload expired. Choose the PDF again.")
    return directory


def _write_meta(directory: Path, meta: dict) -> None:
    (directory / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def _read_meta(directory: Path) -> dict:
    return json.loads((directory / "meta.json").read_text(encoding="utf-8"))


def _sweep() -> None:
    root = settings.temp_work_dir / "uploads"
    if not root.is_dir():
        return
    cutoff = time.time() - _KEEP_SECONDS
    for child in root.iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            continue
