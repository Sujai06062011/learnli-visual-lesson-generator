import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pipeline.usage import summarize_rows


def test_usage_splits_sol_and_astra_and_prices_them():
    rows = [
        {"stage": "chapter-analysis", "topic": "", "model": "gpt-6.2-sol", "status": "ok", "duration_ms": 60000, "input_tokens": 1000, "output_tokens": 500, "at": "2026-12-02T12:00:00Z"},
        {"stage": "lesson-content", "topic": "2.6 Batteries", "model": "gpt-6.2-sol", "status": "ok", "duration_ms": 120000, "input_tokens": 2000, "output_tokens": 3000, "at": "2026-12-02T12:02:00Z"},
        {"stage": "svg", "topic": "2.6 Batteries", "model": "gpt-6.2-astra", "status": "started", "duration_ms": 0, "input_tokens": None, "output_tokens": None, "at": "2026-12-02T12:03:00Z"},
        {"stage": "svg", "topic": "2.6 Batteries", "model": "gpt-6.2-astra", "status": "ok", "duration_ms": 90000, "input_tokens": 4000, "output_tokens": 8000, "at": "2026-12-02T12:04:30Z"},
    ]
    summary = summarize_rows(rows)
    batteries = next(item for item in summary["topics"] if item["title"] == "2.6 Batteries")
    assert batteries["input_tokens"] == 6000
    assert batteries["output_tokens"] == 11000
    assert batteries["duration_seconds"] == 210
    assert batteries["elapsed_seconds"] == 150
    # Sol 2000*2 + 3000*10, Astra 4000*8 + 8000*40, per million.
    assert batteries["cost_usd"] == round((2000 * 2 + 3000 * 10 + 4000 * 8 + 8000 * 40) / 1_000_000, 4)
    assert summary["input_tokens"] == 7000
    assert summary["cost_usd"] == round(batteries["cost_usd"] + (1000 * 2 + 500 * 10) / 1_000_000, 4)


def test_a_topic_that_has_not_started_does_not_mark_the_stage_running():
    from services.progress_manager import combined_stage_status

    assert combined_stage_status(["completed", "pending", "pending"]) == "completed"
    assert combined_stage_status(["pending", "pending"]) == "pending"
    assert combined_stage_status(["in_progress", "pending"]) == "in_progress"


def test_a_finished_lesson_shows_the_review_step_as_done():
    from services.progress_manager import _shown_stage_status

    finished = {
        "status": "completed",
        "stages": [{"stage_id": "review", "status": "needs_revision"}],
    }
    running = {
        "status": "in_progress",
        "stages": [{"stage_id": "review", "status": "needs_revision"}],
    }
    stage = {"stage_id": "review", "status": "needs_revision"}
    assert _shown_stage_status(stage, [finished]) == "completed"
    assert _shown_stage_status(stage, [running]) == "needs_revision"


def test_a_finished_lesson_does_not_keep_technical_validation_failed():
    from services.progress_manager import _shown_stage_status

    topic = {
        "status": "completed",
        "stages": [{"stage_id": "technical", "status": "failed"}],
    }
    stage = {"stage_id": "technical", "status": "failed"}
    assert _shown_stage_status(stage, [topic]) == "completed"


def test_a_missing_log_is_an_empty_summary(tmp_path: Path):
    from pipeline.usage import summarize

    summary = summarize(tmp_path / "missing.jsonl")
    assert summary["input_tokens"] == 0
    assert summary["topics"] == []
    assert json.dumps(summary)
