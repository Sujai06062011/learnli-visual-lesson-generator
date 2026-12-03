"""Copy a finished chapter and its lesson files to Supabase.

Generation keeps running when these settings are empty or the copy fails.
The service role key is used only on the API server.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

import httpx

from config import settings
from database import repository
from pipeline import chapter_analyser, package_builder
from services.textutil import slug

logger = logging.getLogger("learnli.archive")

_ALLOWED_SUFFIXES = {".pdf", ".json", ".html", ".zip"}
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
    prefix = storage_prefix(analysis.grade or job["grade"], analysis.subject or job["subject"], analysis.chapter_number, analysis.chapter_title)
    pdf_object = f"{prefix}/source.pdf"
    analysis_object = f"{prefix}/chapter-analysis.json"
    pdf_path = workspace / "input" / "chapter.pdf"
    if pdf_path.exists():
        _upload(call, pdf_object, pdf_path.read_bytes(), "application/pdf")
    _upload(call, analysis_object, analysis_path.read_bytes(), "application/json")
    chapter = _upsert(
        call,
        "chapters",
        "chapter_key",
        {
            "chapter_key": chapter_key(analysis.grade or job["grade"], analysis.subject or job["subject"], analysis.chapter_number, analysis.chapter_title),
            "grade": str(analysis.grade or job["grade"]),
            "subject": analysis.subject or job["subject"],
            "chapter_number": analysis.chapter_number,
            "title": analysis.chapter_title,
            "source_filename": job.get("filename") or "",
            "page_count": job.get("page_count"),
            "pdf_path": pdf_object if pdf_path.exists() else None,
            "analysis_path": analysis_object,
            "updated_at": repository.utc_now(),
        },
    )
    chapter_id = str(chapter["id"])
    rows: list[dict[str, Any]] = []
    keys: list[str] = []
    for position, topic in enumerate(analysis.topics):
        topic_key = slug(topic.id)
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
        rows.append(
            {
                "chapter_id": chapter_id,
                "topic_key": topic_key,
                "title": topic.title,
                "position": position,
                "status": status,
                "lesson_path": lesson_object,
                "zip_path": zip_object,
                "updated_at": repository.utc_now(),
            }
        )
    if rows:
        _upsert(call, "topics", "chapter_id,topic_key", rows)
    quoted = ",".join(keys)
    if quoted:
        _request(
            call,
            "DELETE",
            f"/rest/v1/topics?chapter_id=eq.{chapter_id}&topic_key=not.in.({quoted})",
        )
    repository.add_event(job_id, "Saved this chapter to the library.", stage_id="package")


def list_chapters(grade: str, subject: str, request: Request | None = None) -> list[dict[str, Any]]:
    if not settings.archive_enabled:
        return []
    call = request or _http
    rows = _request(
        call,
        "GET",
        "/rest/v1/chapters"
        f"?grade=eq.{_query(grade)}&subject=eq.{_query(subject)}"
        "&select=id,chapter_key,grade,subject,chapter_number,title,page_count,updated_at,"
        "topics(topic_key,title,position,status,zip_path)"
        "&order=chapter_number.asc.nullslast,title.asc",
    )
    chapters = rows if isinstance(rows, list) else []
    for chapter in chapters:
        topics = chapter.get("topics") or []
        chapter["topics"] = sorted(topics, key=lambda item: item.get("position") or 0)
    return chapters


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
    }[Path(name).suffix.lower()]
    return content, media, name


def chapter_key(grade: str, subject: str, number: int | None, title: str) -> str:
    number_part = f"{int(number):02d}" if number else "00"
    return f"grade-{slug(str(grade))}-{slug(subject)}-{number_part}-{slug(title)}"


def storage_prefix(grade: str, subject: str, number: int | None, title: str) -> str:
    return chapter_key(grade, subject, number, title)


def require_object_path(value: str) -> str:
    path = (value or "").strip().lstrip("/")
    if not path or ".." in path.split("/") or path.count("/") > 6:
        raise ValueError("That library file is not available.")
    suffix = Path(path).suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        raise ValueError("That library file is not available.")
    if not path.startswith("grade-"):
        raise ValueError("That library file is not available.")
    return path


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
    headers = {
        "apikey": settings.supabase_service_role_key,
        "authorization": f"Bearer {settings.supabase_service_role_key}",
    }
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
        raise RuntimeError(f"Supabase returned {response.status_code} for {method} {url.split('?')[0]}.")
    if raw:
        return response.content
    if not response.content:
        return []
    return response.json()


def _query(value: str) -> str:
    return value.replace(" ", "%20")
