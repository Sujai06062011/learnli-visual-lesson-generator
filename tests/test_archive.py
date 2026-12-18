import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from database import repository
from schemas.models import ChapterAnalysis, TopicOutline
from services import archive


def test_a_cleared_download_is_restored_from_storage():
    chapter = {
        "id": "11111111-1111-1111-1111-111111111111",
        "chapter_key": "02-electrochemistry",
        "topics": [
            {"topic_key": "2-8-corrosion", "title": "2.8 Corrosion", "position": 8, "status": "pending", "zip_path": None},
            {
                "topic_key": "2-6-batteries",
                "title": "2.6 Batteries",
                "position": 6,
                "status": "ready",
                "zip_path": "cbse/12/chemistry/02-electrochemistry/topics/2-6-batteries/lesson.zip",
            },
        ],
    }
    patched = []

    def fake(method, url, **kwargs):
        if method == "POST" and url.endswith("/storage/v1/object/list/lessons"):
            if kwargs["json_body"]["prefix"].endswith("2-8-corrosion"):
                return [{"name": "lesson.zip"}, {"name": "lesson.html"}]
            return []
        if method == "PATCH":
            patched.append(kwargs["json_body"])
            return []
        raise AssertionError(url)

    archive._restore_downloads(fake, chapter, "cbse", "12", "Chemistry")
    assert chapter["topics"][0]["status"] == "ready"
    assert chapter["topics"][0]["zip_path"].endswith("/topics/2-8-corrosion/lesson.zip")
    assert patched[0]["zip_path"] == chapter["topics"][0]["zip_path"]
    assert chapter["topics"][1]["zip_path"].endswith("2-6-batteries/lesson.zip")


def test_archive_stays_quiet_without_supabase(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    called = False

    def fail(**_kwargs):
        nonlocal called
        called = True
        raise AssertionError("Supabase was called")

    archive.sync_job("job_0123456789abcdef", request=fail)
    assert called is False
    assert archive.list_chapters("12", "Chemistry", request=fail) == []


def test_new_supabase_keys_are_not_sent_as_bearer_tokens():
    secret = archive._auth_headers("sb_secret_example")
    assert secret == {"apikey": "sb_secret_example"}
    legacy = archive._auth_headers("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.example")
    assert legacy["apikey"].startswith("eyJ")
    assert legacy["authorization"].startswith("Bearer eyJ")


def test_object_paths_stay_inside_the_library():
    assert archive.grade_key("12") == "12"
    assert archive.grade_key("KG") == "kg"
    assert archive.chapter_key(2, "Electrochemistry") == "02-electrochemistry"
    assert archive.storage_prefix("cbse", "12", "Chemistry", "02-electrochemistry") == "cbse/12/chemistry/02-electrochemistry"
    assert archive.require_object_path("cbse/12/chemistry/02-electrochemistry/topics/corrosion/lesson.zip").endswith("lesson.zip")
    for blocked in ("../secret.zip", "cbse/../../x.zip", "notes.txt", "/etc/passwd"):
        try:
            archive.require_object_path(blocked)
        except ValueError:
            continue
        raise AssertionError(blocked)


def test_sync_uploads_the_chapter_and_a_finished_lesson(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")
    previous = repository._connection
    repository._connection = None
    workspace = tmp_path / "job_0123456789abcdef"
    (workspace / "input").mkdir(parents=True)
    (workspace / "analysis").mkdir()
    (workspace / "html" / "corrosion").mkdir(parents=True)
    (workspace / "input" / "chapter.pdf").write_bytes(b"%PDF-1.4")
    (workspace / "html" / "corrosion" / "lesson.html").write_text("<html></html>", encoding="utf-8")
    (workspace / "content").mkdir()
    (workspace / "content" / "corrosion.json").write_text("{}", encoding="utf-8")
    analysis = ChapterAnalysis(
        chapter_title="Electrochemistry",
        chapter_number=2,
        grade="12",
        subject="Chemistry",
        topics=[TopicOutline(id="corrosion", title="2.8 Corrosion")],
    )
    (workspace / "analysis" / "chapter_analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")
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
            "status": "ready",
            "created_at": repository.utc_now(),
            "workspace": str(workspace),
            "generation_mode": "openai",
            "warnings_json": "[]",
        }
    )
    calls: list[str] = []

    def fake(method, url, **kwargs):
        calls.append(f"{method} {url}")
        if method == "POST" and "/rest/v1/boards" in url:
            return [{"id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"}]
        if method == "POST" and "/rest/v1/grades" in url:
            return [{"id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"}]
        if method == "POST" and "/rest/v1/subjects" in url:
            return [{"id": "cccccccc-cccc-cccc-cccc-cccccccccccc"}]
        if method == "POST" and "/rest/v1/chapters" in url:
            return [{"id": "11111111-1111-1111-1111-111111111111"}]
        if kwargs.get("raw"):
            return b"zip"
        return []

    try:
        archive.sync_job("job_0123456789abcdef", request=fake)
    finally:
        repository._connection = previous
    joined = "\n".join(calls)
    assert "https://example.supabase.co/storage/v1/object/lessons/cbse/12/chemistry/02-electrochemistry/source.pdf" in joined
    assert "/topics/corrosion/lesson.zip" in joined
    assert "/topics/corrosion/content.json" in joined
    assert "/topics/corrosion/progress.json" in joined
    assert "/rest/v1/boards?on_conflict=board_key" in joined
    assert "/rest/v1/chapters?on_conflict=subject_id,chapter_key" in joined
    assert json.loads((workspace / "analysis" / "chapter_analysis.json").read_text(encoding="utf-8"))["chapter_title"] == "Electrochemistry"


def test_topics_with_and_without_a_lesson_are_saved_separately(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")
    previous = repository._connection
    repository._connection = None
    workspace = tmp_path / "job_abcdef0123456789"
    (workspace / "analysis").mkdir(parents=True)
    (workspace / "html" / "circuit").mkdir(parents=True)
    (workspace / "html" / "circuit" / "lesson.html").write_text("<html></html>", encoding="utf-8")
    analysis = ChapterAnalysis(
        chapter_title="Electricity",
        chapter_number=0,
        grade="10",
        subject="Science",
        topics=[
            TopicOutline(id="circuit", title="11.3 Circuit Diagram"),
            TopicOutline(id="ohms-law", title="11.4 Ohm's Law"),
        ],
    )
    (workspace / "analysis" / "chapter_analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")
    repository.create_job(
        {
            "id": "job_abcdef0123456789",
            "grade": "10",
            "subject": "Science",
            "chapter_name": "Electricity",
            "detected_chapter_name": "Electricity",
            "chapter_number": 0,
            "filename": "jesc111.pdf",
            "size_bytes": 8,
            "page_count": 24,
            "status": "ready",
            "created_at": repository.utc_now(),
            "workspace": str(workspace),
            "generation_mode": "openai",
            "warnings_json": "[]",
        }
    )
    topic_posts: list[list[dict]] = []

    def fake(method, url, **kwargs):
        if method == "POST" and "/rest/v1/boards" in url:
            return [{"id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"}]
        if method == "POST" and "/rest/v1/grades" in url:
            return [{"id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"}]
        if method == "POST" and "/rest/v1/subjects" in url:
            return [{"id": "cccccccc-cccc-cccc-cccc-cccccccccccc"}]
        if method == "POST" and "/rest/v1/chapters" in url:
            return [{"id": "11111111-1111-1111-1111-111111111111"}]
        if method == "POST" and "/rest/v1/topics" in url:
            topic_posts.append(kwargs["json_body"])
            return []
        if kwargs.get("raw"):
            return b"zip"
        return []

    try:
        archive.sync_job("job_abcdef0123456789", request=fake)
    finally:
        repository._connection = previous
    assert len(topic_posts) == 2
    ready = next(batch for batch in topic_posts if "lesson_path" in batch[0])
    waiting = next(batch for batch in topic_posts if "lesson_path" not in batch[0])
    assert ready[0]["topic_key"] == "circuit"
    assert ready[0]["lesson_path"].endswith("/topics/circuit/lesson.html")
    assert waiting[0]["topic_key"] == "ohms-law"
    assert "lesson_path" not in waiting[0]
