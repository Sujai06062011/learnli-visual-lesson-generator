import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from database import repository
from schemas.models import ChapterAnalysis, TopicOutline
from services import archive
from services.library_run import open_saved_topic, topic_ids_for


def _analysis() -> ChapterAnalysis:
    return ChapterAnalysis(
        chapter_title="Electrochemistry",
        chapter_number=2,
        grade="12",
        subject="Chemistry",
        topics=[
            TopicOutline(id="electrochemical-cells", title="2.1 Electrochemical Cells"),
            TopicOutline(id="corrosion", title="2.8 Corrosion"),
        ],
    )


def test_saved_chapter_row_keeps_its_place_in_the_syllabus():
    row = archive.normalize_chapter(
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "title": "Electrochemistry",
            "chapter_number": 2,
            "page_count": 30,
            "pdf_path": "cbse/12/chemistry/02-electrochemistry/source.pdf",
            "analysis_path": "cbse/12/chemistry/02-electrochemistry/chapter-analysis.json",
            "source_filename": "lech102.pdf",
            "subjects": {"name": "Chemistry", "grades": {"grade_key": "12", "boards": {"board_key": "cbse"}}},
            "topics": [{"topic_key": "corrosion", "title": "2.8 Corrosion", "position": 2, "status": "pending", "zip_path": None}],
        }
    )
    assert row["grade"] == "12"
    assert row["subject"] == "Chemistry"
    assert row["board"] == "cbse"
    assert row["topics"][0]["topic_key"] == "corrosion"
    try:
        archive.get_chapter("../secret")
    except ValueError:
        return
    raise AssertionError("A chapter id outside the library was accepted")


def test_a_saved_topic_is_opened_without_the_pdf(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    previous = repository._connection
    repository._connection = None
    analysis = _analysis()
    chapter = {
        "grade": "12",
        "subject": "Chemistry",
        "page_count": 30,
        "source_filename": "lech102.pdf",
    }
    try:
        job_id, topic_ids, resume = open_saved_topic(chapter, analysis, ["corrosion"], None, rerun=False)
        job = repository.get_job(job_id)
        stages = {row["stage_id"]: row["status"] for row in repository.list_stages(job_id)}
        topics = repository.list_topics(job_id)
    finally:
        repository._connection = previous
    assert topic_ids == ["corrosion"]
    assert resume == "content"
    assert topic_ids_for(analysis, ["2.8 Corrosion"]) == []
    assert job["status"] == "ready"
    assert stages["extract"] == "completed"
    assert stages["analyse"] == "completed"
    assert stages["topics"] == "completed"
    assert [topic["topic_id"] for topic in topics] == ["electrochemical-cells", "corrosion"]
    workspace = Path(job["workspace"])
    assert (workspace / "analysis" / "chapter_analysis.json").exists()
    assert not (workspace / "input" / "chapter.pdf").exists()
    assert not (workspace / "extracted").exists()


def test_a_saved_topic_continues_from_the_pictures(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    previous = repository._connection
    repository._connection = None
    analysis = _analysis()
    chapter = {"grade": "12", "subject": "Chemistry", "page_count": 30, "source_filename": "lech102.pdf"}
    checkpoints = {
        "corrosion": {
            "content.json": b'{"title":"Corrosion"}',
            "storyboard.json": b'{"slots":[]}',
            "review.json": b'{"status":"APPROVED"}',
            "1.1.svg": b"<svg></svg>",
            "1.1.json": b'{"id":"visual-1-1","html":"<svg></svg>"}',
        }
    }
    try:
        job_id, _topic_ids, resume = open_saved_topic(
            chapter, analysis, ["corrosion"], None, rerun=False, checkpoints=checkpoints
        )
        job = repository.get_job(job_id)
        stages = {row["stage_id"]: row["status"] for row in repository.list_stages(job_id)}
        topic_stages = {
            row["stage_id"]: row["status"]
            for row in repository.list_topics(job_id)[1]["stages"]
        }
        workspace = Path(job["workspace"])
    finally:
        repository._connection = previous
    assert resume == "svg"
    assert stages["content"] == "completed"
    assert stages["storyboard"] == "completed"
    assert stages["review"] == "completed"
    assert topic_stages["review"] == "completed"
    assert (workspace / "content" / "corrosion.json").read_bytes().startswith(b"{")
    assert (workspace / "svg" / "frames" / "corrosion" / "1.1.svg").read_bytes() == b"<svg></svg>"
    assert job["current_stage"] == "svg"
