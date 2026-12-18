"""Copy a finished chapter and its lesson files to Supabase.

Generation keeps running when these settings are empty or the copy fails.
The service role key is used only on the API server.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable

import httpx

from config import settings
from database import repository
from pipeline import chapter_analyser, package_builder
from services.textutil import slug

logger = logging.getLogger("learnli.archive")

_ALLOWED_SUFFIXES = {".pdf", ".json", ".html", ".zip", ".svg"}
_STEP_FILES = (
    ("content", "content.json"),
    ("storyboard", "storyboard.json"),
    ("review", "review.json"),
    ("svg", "visuals.json"),
)
_BOARDS = {
    "cbse": ("CBSE", "national"),
    "icse": ("ICSE", "national"),
}
Request = Callable[..., Any]


def sync_job(job_id: str, request: Request | None = None) -> None:
    if not settings.archive_enabled:
        return
    job = repository.get_job(job_id)
    if job is None:
        return
    workspace = Path(job["workspace"])
    analysis_path = workspace / "analysis" / "chapter_analysis.json"
    if not analysis_path.exists():
        return
    analysis = chapter_analyser.load_analysis(analysis_path)
    call = request or _http
    grade = str(analysis.grade or job["grade"])
    subject = str(analysis.subject or job["subject"])
    subject_id, prefix, stored_chapter_key = _place(call, "cbse", grade, subject, analysis.chapter_number, analysis.chapter_title)
    pdf_object = f"{prefix}/source.pdf"
    analysis_object = f"{prefix}/chapter-analysis.json"
    pdf_path = workspace / "input" / "chapter.pdf"
    if pdf_path.exists():
        _upload(call, pdf_object, pdf_path.read_bytes(), "application/pdf")
    _upload(call, analysis_object, analysis_path.read_bytes(), "application/json")
    chapter_payload = {
        "subject_id": subject_id,
        "chapter_key": stored_chapter_key,
        "chapter_number": analysis.chapter_number,
        "title": analysis.chapter_title,
        "source_filename": job.get("filename") or "",
        "page_count": job.get("page_count"),
        "analysis_path": analysis_object,
        "updated_at": repository.utc_now(),
    }
    if pdf_path.exists():
        chapter_payload["pdf_path"] = pdf_object
    chapter = _upsert(call, "chapters", "subject_id,chapter_key", chapter_payload)
    chapter_id = str(chapter["id"])
    rows: list[dict[str, Any]] = []
    keys: list[str] = []
    used_keys: set[str] = set()
    for position, topic in enumerate(analysis.topics):
        topic_key = slug(topic.id)
        if topic_key in used_keys:
            topic_key = f"{topic_key[:50]}-{position + 1}".strip("-")
        used_keys.add(topic_key)
        keys.append(topic_key)
        lesson = workspace / "html" / topic.id / "lesson.html"
        lesson_object = None
        zip_object = None
        status = "pending"
        if lesson.exists():
            status = "ready"
            lesson_object = f"{prefix}/topics/{topic_key}/lesson.html"
            zip_object = f"{prefix}/topics/{topic_key}/lesson.zip"
            _upload(call, lesson_object, lesson.read_bytes(), "text/html; charset=utf-8")
            archive = package_builder.zip_topic(workspace, analysis, topic.id)
            _upload(call, zip_object, archive.read_bytes(), "application/zip")
        _upload_checkpoint(call, prefix, topic_key, workspace, topic.id)
        row = {
            "chapter_id": chapter_id,
            "topic_key": topic_key,
            "title": topic.title,
            "position": position,
            "updated_at": repository.utc_now(),
        }
        if lesson.exists():
            row["status"] = status
            row["lesson_path"] = lesson_object
            row["zip_path"] = zip_object
        rows.append(row)
    # A topic that has a lesson carries extra fields. Supabase rejects one request
    # whose rows do not all have the same fields, which happens when only one topic was generated.
    ready = [row for row in rows if "lesson_path" in row]
    waiting = [row for row in rows if "lesson_path" not in row]
    if ready:
        _upsert(call, "topics", "chapter_id,topic_key", ready)
    if waiting:
        _upsert(call, "topics", "chapter_id,topic_key", waiting)
    quoted = ",".join(keys)
    if quoted:
        _request(
            call,
            "DELETE",
            f"/rest/v1/topics?chapter_id=eq.{chapter_id}&topic_key=not.in.({quoted})",
        )
    repository.add_event(job_id, "Saved this chapter to the library.", stage_id="package")


def list_chapters(grade: str, subject: str, board: str = "cbse", request: Request | None = None) -> list[dict[str, Any]]:
    if not settings.archive_enabled:
        return []
    call = request or _http
    board_row = _first(call, f"/rest/v1/boards?board_key=eq.{_query(slug(board))}&select=id")
    if board_row is None:
        return []
    grade_row = _first(
        call,
        f"/rest/v1/grades?board_id=eq.{board_row['id']}&grade_key=eq.{_query(grade_key(grade))}&select=id",
    )
    if grade_row is None:
        return []
    subject_row = _first(
        call,
        f"/rest/v1/subjects?grade_id=eq.{grade_row['id']}&subject_key=eq.{_query(slug(subject))}&select=id",
    )
    if subject_row is None:
        return []
    rows = _request(
        call,
        "GET",
        "/rest/v1/chapters"
        f"?subject_id=eq.{subject_row['id']}"
        "&select=id,chapter_key,chapter_number,title,page_count,analysis_path,updated_at,"
        "topics(topic_key,title,position,status,zip_path)"
        "&order=chapter_number.asc.nullslast,title.asc",
    )
    chapters = rows if isinstance(rows, list) else []
    for chapter in chapters:
        topics = chapter.get("topics") or []
        chapter["topics"] = sorted(topics, key=lambda item: item.get("position") or 0)
        _restore_downloads(call, chapter, board, grade, subject)
    return chapters


_CHAPTER_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def get_chapter(chapter_id: str, request: Request | None = None) -> dict[str, Any] | None:
    if not _CHAPTER_ID.match(chapter_id or ""):
        raise ValueError("That chapter is not in the library.")
    if not settings.archive_enabled:
        return None
    call = request or _http
    row = _first(
        call,
        "/rest/v1/chapters"
        f"?id=eq.{chapter_id}"
        "&select=id,chapter_key,chapter_number,title,page_count,pdf_path,analysis_path,source_filename,"
        "subjects(name,grades(grade_key,boards(board_key))),"
        "topics(topic_key,title,position,status,zip_path)",
    )
    if row is None:
        return None
    return normalize_chapter(row)


def normalize_chapter(row: dict[str, Any]) -> dict[str, Any]:
    subject = _one(row.get("subjects"))
    grade = _one(subject.get("grades"))
    board = _one(grade.get("boards"))
    topics = sorted(row.get("topics") or [], key=lambda item: item.get("position") or 0)
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "chapter_number": row.get("chapter_number"),
        "page_count": row.get("page_count"),
        "pdf_path": row.get("pdf_path"),
        "analysis_path": row.get("analysis_path"),
        "source_filename": row.get("source_filename") or "chapter.pdf",
        "subject": subject.get("name") or "",
        "grade": str(grade.get("grade_key") or ""),
        "board": board.get("board_key") or "cbse",
        "topics": topics,
    }


def download(object_path: str, request: Request | None = None) -> tuple[bytes, str, str]:
    safe = require_object_path(object_path)
    call = request or _http
    content = _request(call, "GET", f"/storage/v1/object/lessons/{safe}", raw=True)
    name = safe.rsplit("/", 1)[-1]
    media = {
        ".pdf": "application/pdf",
        ".json": "application/json",
        ".html": "text/html; charset=utf-8",
        ".zip": "application/zip",
        ".svg": "image/svg+xml",
    }[Path(name).suffix.lower()]
    return content, media, name


def resume_stage(names: set[str]) -> str:
    """The first topic step that still has to run."""
    for stage, name in _STEP_FILES:
        if name not in names:
            return stage
    return "html"


def checkpoint_files(workspace: Path, topic_id: str) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    locations = {
        "content.json": workspace / "content" / f"{topic_id}.json",
        "storyboard.json": workspace / "storyboards" / f"{topic_id}.json",
        "review.json": workspace / "reviews" / f"{topic_id}.json",
        "visuals.json": workspace / "svg" / f"{topic_id}.json",
    }
    for name, path in locations.items():
        if path.is_file():
            files[name] = path.read_bytes()
    frame_dir = workspace / "svg" / "frames" / topic_id
    if frame_dir.is_dir():
        for path in sorted(frame_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in {".svg", ".json"} and _safe_file_name(path.name):
                files[path.name] = path.read_bytes()
    return files


def place_checkpoint(workspace: Path, topic_id: str, files: dict[str, bytes]) -> None:
    locations = {
        "content.json": workspace / "content" / f"{topic_id}.json",
        "storyboard.json": workspace / "storyboards" / f"{topic_id}.json",
        "review.json": workspace / "reviews" / f"{topic_id}.json",
        "visuals.json": workspace / "svg" / f"{topic_id}.json",
    }
    for name, content in files.items():
        if not _safe_file_name(name):
            continue
        if name in locations:
            destination = locations[name]
        elif name.endswith(".svg") or name.endswith(".json"):
            destination = workspace / "svg" / "frames" / topic_id / name
        else:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)


def fetch_checkpoint(analysis_path: str, topic_key: str, request: Request | None = None) -> dict[str, bytes]:
    if not settings.archive_enabled:
        return {}
    prefix = _topic_prefix(analysis_path, topic_key)
    try:
        raw, _, _ = download(f"{prefix}/progress.json", request)
        manifest = json.loads(raw)
    except Exception:
        return {}
    files: dict[str, bytes] = {}
    for name in manifest.get("files") or []:
        if not _safe_file_name(str(name)):
            continue
        try:
            content, _, _ = download(f"{prefix}/{name}", request)
        except Exception:
            continue
        files[str(name)] = content
    return files


def reset_topic_progress(analysis_path: str, topic_key: str, request: Request | None = None) -> None:
    if not settings.archive_enabled:
        return
    call = request or _http
    prefix = _topic_prefix(analysis_path, topic_key)
    _upload(call, f"{prefix}/progress.json", b'{"resume_stage":"content","files":[]}', "application/json")


def chapter_key(number: int | None, title: str) -> str:
    number_part = f"{int(number):02d}" if number else "00"
    return f"{number_part}-{slug(title)}"


def storage_prefix(board: str, grade: str, subject: str, chapter: str) -> str:
    return f"{slug(board)}/{grade_key(grade)}/{slug(subject)}/{chapter}"


def grade_key(value: str) -> str:
    raw = str(value or "").strip().lower().replace(" ", "")
    if raw in {"kg", "k.g.", "kindergarten"}:
        return "kg"
    if raw.isdigit():
        return str(int(raw))
    return slug(raw)


def grade_label(key: str) -> str:
    if key == "kg":
        return "KG"
    if key.isdigit():
        return f"Class {int(key)}"
    return key


def grade_sort(key: str) -> int:
    if key == "kg":
        return 0
    if key.isdigit():
        return int(key)
    return 100


def require_object_path(value: str) -> str:
    path = (value or "").strip().lstrip("/")
    parts = path.split("/")
    if not path or ".." in parts or len(parts) > 7 or not parts[0]:
        raise ValueError("That library file is not available.")
    suffix = Path(path).suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        raise ValueError("That library file is not available.")
    if slug(parts[0]) != parts[0]:
        raise ValueError("That library file is not available.")
    return path


def _place(call: Request, board: str, grade: str, subject: str, number: int | None, title: str) -> tuple[str, str, str]:
    board_key = slug(board)
    name, kind = _BOARDS.get(board_key, (board_key.upper(), "other"))
    board_row = _upsert(call, "boards", "board_key", {"board_key": board_key, "name": name, "kind": kind})
    key = grade_key(grade)
    grade_row = _upsert(
        call,
        "grades",
        "board_id,grade_key",
        {"board_id": board_row["id"], "grade_key": key, "label": grade_label(key), "sort_order": grade_sort(key)},
    )
    subject_row = _upsert(
        call,
        "subjects",
        "grade_id,subject_key",
        {"grade_id": grade_row["id"], "subject_key": slug(subject), "name": subject.strip() or "Subject"},
    )
    stored_chapter_key = chapter_key(number, title)
    prefix = storage_prefix(board_key, key, slug(subject), stored_chapter_key)
    return str(subject_row["id"]), prefix, stored_chapter_key


def _restore_downloads(call: Request, chapter: dict[str, Any], board: str, grade: str, subject: str) -> None:
    """A later topic run used to clear the download path. The file is still in storage."""
    chapter_key_value = chapter.get("chapter_key")
    chapter_id = chapter.get("id")
    if not chapter_key_value or not chapter_id:
        return
    prefix = storage_prefix(board, grade, subject, str(chapter_key_value))
    for topic in chapter.get("topics") or []:
        if topic.get("zip_path") or not topic.get("topic_key"):
            continue
        folder = f"{prefix}/topics/{topic['topic_key']}"
        try:
            names = _object_names(call, folder)
        except Exception:
            continue
        if "lesson.zip" not in names:
            continue
        payload: dict[str, Any] = {"status": "ready", "zip_path": f"{folder}/lesson.zip"}
        if "lesson.html" in names:
            payload["lesson_path"] = f"{folder}/lesson.html"
        try:
            _request(
                call,
                "PATCH",
                f"/rest/v1/topics?chapter_id=eq.{chapter_id}&topic_key=eq.{_query(str(topic['topic_key']))}",
                json_body=payload,
                prefer="return=minimal",
            )
        except Exception:
            logger.warning("Could not restore the download for %s", topic["topic_key"], exc_info=True)
            continue
        topic["status"] = "ready"
        topic["zip_path"] = payload["zip_path"]


def _object_names(call: Request, folder: str) -> set[str]:
    rows = _request(
        call,
        "POST",
        "/storage/v1/object/list/lessons",
        json_body={"prefix": folder, "limit": 100},
    )
    if not isinstance(rows, list):
        return set()
    return {str(row.get("name")) for row in rows if isinstance(row, dict) and row.get("name")}


def _topic_prefix(analysis_path: str, topic_key: str) -> str:
    parent = require_object_path(analysis_path).rsplit("/", 1)[0]
    key = slug(topic_key)
    if not key:
        raise ValueError("That topic is not in the library.")
    return f"{parent}/topics/{key}"


def _safe_file_name(name: str) -> bool:
    return bool(name) and "/" not in name and "\\" not in name and ".." not in name and not name.startswith(".")


def _upload_checkpoint(call: Request, prefix: str, topic_key: str, workspace: Path, topic_id: str) -> None:
    files = checkpoint_files(workspace, topic_id)
    if not files:
        return
    folder = f"{prefix}/topics/{topic_key}"
    for name, content in files.items():
        media = "image/svg+xml" if name.endswith(".svg") else "application/json"
        _upload(call, f"{folder}/{name}", content, media)
    manifest = {"resume_stage": resume_stage(set(files)), "files": sorted(files)}
    _upload(call, f"{folder}/progress.json", json.dumps(manifest).encode("utf-8"), "application/json")


def _one(value: Any) -> dict[str, Any]:
    if isinstance(value, list):
        return value[0] if value else {}
    if isinstance(value, dict):
        return value
    return {}


def _first(call: Request, path: str) -> dict[str, Any] | None:
    rows = _request(call, "GET", path)
    if not isinstance(rows, list) or not rows:
        return None
    return rows[0]


def _upsert(call: Request, table: str, on_conflict: str, payload: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any] | list[Any]:
    rows = _request(
        call,
        "POST",
        f"/rest/v1/{table}?on_conflict={on_conflict}",
        json_body=payload,
        prefer="resolution=merge-duplicates,return=representation",
    )
    if isinstance(payload, dict):
        if not isinstance(rows, list) or not rows:
            raise RuntimeError(f"Supabase did not return the saved {table} row.")
        return rows[0]
    return rows if isinstance(rows, list) else []


def _upload(call: Request, object_path: str, content: bytes, content_type: str) -> None:
    _request(
        call,
        "POST",
        f"/storage/v1/object/lessons/{object_path}",
        content=content,
        content_type=content_type,
        extra_headers={"x-upsert": "true"},
    )


def _request(
    call: Request,
    method: str,
    path: str,
    *,
    json_body: Any = None,
    content: bytes | None = None,
    content_type: str | None = None,
    prefer: str | None = None,
    extra_headers: dict[str, str] | None = None,
    raw: bool = False,
) -> Any:
    headers = _auth_headers(settings.supabase_service_role_key)
    if prefer:
        headers["prefer"] = prefer
    if content_type:
        headers["content-type"] = content_type
    if extra_headers:
        headers.update(extra_headers)
    return call(method, f"{settings.supabase_url}{path}", headers=headers, json_body=json_body, content=content, raw=raw)


def _http(method: str, url: str, *, headers: dict[str, str], json_body: Any = None, content: bytes | None = None, raw: bool = False) -> Any:
    response = httpx.request(method, url, headers=headers, json=json_body, content=content, timeout=60)
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:300]
        raise RuntimeError(f"Supabase returned {response.status_code} for {method} {url.split('?')[0]}. {detail}")
    if raw:
        return response.content
    if not response.content:
        return []
    return response.json()


def _auth_headers(key: str) -> dict[str, str]:
    # The new sb_secret key is not a JWT. Sending it as a bearer token makes Supabase return 403.
    headers = {"apikey": key}
    if key.startswith("eyJ"):
        headers["authorization"] = f"Bearer {key}"
    return headers


def _query(value: str) -> str:
    return value.replace(" ", "%20")
