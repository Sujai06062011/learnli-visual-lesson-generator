import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from database import repository
from pipeline.svg_generator import _cached_picture, _store_picture
from schemas.models import VisualSequence
from services import openai_client
from services.resume import retry_target


class Busy(RuntimeError):
    status_code = 503


def test_a_busy_openai_response_is_tried_again(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(openai_client.time, "sleep", lambda _seconds: None)
    calls = {"count": 0}

    def parse(*_args, **_kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise Busy("Error code: 503 - Our servers are currently overloaded. Please try again later.")
        return "picture", 2, 3, "resp_1"

    monkeypatch.setattr(openai_client, "_parse", parse)
    monkeypatch.setattr(openai_client, "_note_retry", lambda *_args: None)
    assert openai_client.complete("svg", dict, "draw", "{}", substep="1.1") == "picture"
    assert calls["count"] == 2


def test_a_rejected_request_is_not_retried(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    calls = {"count": 0}

    def parse(*_args, **_kwargs):
        calls["count"] += 1
        raise RuntimeError("Error code: 400 - invalid image")

    monkeypatch.setattr(openai_client, "_parse", parse)
    try:
        openai_client.complete("svg", dict, "draw", "{}")
    except RuntimeError as exc:
        assert "400" in str(exc)
    else:
        raise AssertionError("A rejected request was accepted")
    assert calls["count"] == 1


def test_a_saved_picture_is_reused_and_a_failed_topic_resumes_there(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    previous = repository._connection
    repository._connection = None
    frame_dir = tmp_path / "frames"
    sequence = VisualSequence(id="visual-1-1", html="<svg></svg>")
    _store_picture(frame_dir, "1.1", sequence, "<svg></svg>")
    loaded = _cached_picture(frame_dir, "1.1")
    repository.create_job(
        {
            "id": "job_0123456789abcdef",
            "grade": "12",
            "subject": "Chemistry",
            "chapter_name": "Electrochemistry",
            "detected_chapter_name": "Electrochemistry",
            "chapter_number": 2,
            "filename": "lech102.pdf",
            "size_bytes": 8,
            "page_count": 30,
            "status": "failed",
            "created_at": repository.utc_now(),
            "workspace": str(tmp_path / "job_0123456789abcdef"),
            "generation_mode": "openai",
            "warnings_json": "[]",
        }
    )
    repository.replace_topics(
        "job_0123456789abcdef",
        [
            {"id": "electrochemical-cells", "title": "2.1 Electrochemical Cells"},
            {"id": "corrosion", "title": "2.8 Corrosion"},
        ],
    )
    repository.update_topic("job_0123456789abcdef", "corrosion", status="failed", detail="OpenAI is busy")
    repository.set_topic_stage("job_0123456789abcdef", "corrosion", "svg", "failed", "503")
    try:
        target = retry_target("job_0123456789abcdef")
    finally:
        repository._connection = previous
    assert loaded is not None
    assert loaded[1] == "<svg></svg>"
    assert _cached_picture(frame_dir, "1.2") is None
    assert target == (["corrosion"], "svg")


def test_a_failed_job_does_not_keep_a_remaining_time(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    previous = repository._connection
    repository._connection = None
    now = repository.utc_now()
    repository.create_job(
        {
            "id": "job_abcdef0123456789",
            "grade": "10",
            "subject": "Science",
            "chapter_name": "Electricity",
            "detected_chapter_name": "Electricity",
            "chapter_number": 11,
            "filename": "jesc111.pdf",
            "size_bytes": 8,
            "page_count": 24,
            "status": "failed",
            "created_at": now,
            "workspace": str(tmp_path / "job_abcdef0123456789"),
            "generation_mode": "openai",
            "warnings_json": "[]",
        }
    )
    repository.update_job("job_abcdef0123456789", started_at=now, status="failed", error="lesson invalid", eta_seconds=180)
    for stage_id in ("extract", "analyse", "topics"):
        repository.set_stage("job_abcdef0123456789", stage_id, "completed", "done")
    repository.replace_topics("job_abcdef0123456789", [{"id": "ohms-law", "title": "11.4 Ohm's Law"}])
    repository.update_topic("job_abcdef0123456789", "ohms-law", status="failed", detail="lesson invalid")
    try:
        from services.progress_manager import refresh

        refresh("job_abcdef0123456789")
        saved = repository.get_job("job_abcdef0123456789")
    finally:
        repository._connection = previous
    assert saved is not None
    assert saved["eta_seconds"] is None
