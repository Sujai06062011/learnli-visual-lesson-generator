import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from services.pdf_upload import UploadRejected, add_chunk, finish_upload, open_upload


def test_pieces_join_back_into_the_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    payload = b"%PDF-" + b"a" * 5000
    open_upload("up_0123456789abcdef", "chapter.pdf", len(payload), "12", "Biology", "0")
    add_chunk("up_0123456789abcdef", 0, payload[:3000])
    add_chunk("up_0123456789abcdef", 1, payload[3000:])
    finished = finish_upload("up_0123456789abcdef")
    assert finished["payload"] == payload
    assert finished["subject"] == "Biology"
    assert finished["strict_layout"] == "0"


def test_a_missing_piece_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    open_upload("up_0123456789abcdef", "chapter.pdf", 8, "12", "Biology", "1")
    add_chunk("up_0123456789abcdef", 1, b"12345678")
    with pytest.raises(UploadRejected):
        finish_upload("up_0123456789abcdef")
