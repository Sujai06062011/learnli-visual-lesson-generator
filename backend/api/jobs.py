"""Generation job routes."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from api.deps import authorize, require_job_id, require_topic_id
from config import settings
from database import repository
from pipeline import chapter_analyser, pdf_extractor
from pipeline.pdf_extractor import PdfRejected
from schemas.models import ChapterPatch, TopicSelection
from services.job_manager import JobBusy, manager
from services.pdf_upload import UploadRejected, add_chunk, finish_upload, open_upload
from services.progress_manager import refresh, snapshot
from services.resume import retry_target

router = APIRouter(prefix="/jobs", dependencies=[Depends(authorize)])

_GRADES = {"6", "7", "8", "9", "10", "11", "12"}
_SUBJECTS = {"Physics", "Chemistry", "Biology", "Science", "Maths"}


class PdfUploadStart(BaseModel):
    filename: str
    size: int
    grade: str
    subject: str
    strict_layout: str = "1"


@router.post("/uploads")
def start_pdf_upload(body: PdfUploadStart) -> dict:
    _check_choice(body.grade, body.subject)
    filename = _pdf_name(body.filename)
    limit = settings.max_pdf_size_mb * 1024 * 1024
    if body.size > limit:
        raise HTTPException(status_code=413, detail=f"The PDF is larger than {settings.max_pdf_size_mb} MB.")
    if body.size < 5:
        raise HTTPException(status_code=422, detail="Upload a PDF chapter.")
    upload_id = "up_" + secrets.token_hex(8)
    try:
        open_upload(upload_id, filename, body.size, body.grade, body.subject, body.strict_layout)
    except UploadRejected as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc
    return {"upload_id": upload_id}


@router.post("/uploads/{upload_id}/chunks")
async def receive_pdf_chunk(upload_id: str, request: Request, index: int = Query(0)) -> dict:
    payload = await request.body()
    try:
        add_chunk(upload_id, index, payload)
    except UploadRejected as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc
    return {"received": index}


@router.post("/uploads/{upload_id}/finish")
def finish_pdf_chunk_upload(upload_id: str) -> dict:
    try:
        meta = finish_upload(upload_id)
    except UploadRejected as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc
    return _store_pdf(
        meta["filename"],
        meta["payload"],
        meta["grade"],
        meta["subject"],
        str(meta.get("strict_layout") or "1"),
    )


@router.post("")
async def create_job(
    grade: str = Form(...),
    subject: str = Form(...),
    file: UploadFile = File(...),
    strict_layout: str = Form("1"),
) -> dict:
    _check_choice(grade, subject)
    filename = _pdf_name(file.filename or "chapter.pdf")
    payload = await file.read()
    return _store_pdf(filename, payload, grade, subject, strict_layout)


def _check_choice(grade: str, subject: str) -> None:
    if grade not in _GRADES or subject not in _SUBJECTS:
        raise HTTPException(status_code=422, detail="Choose a grade from 6 to 12 and Physics, Chemistry, Biology, Science, or Maths.")


def _pdf_name(filename: str) -> str:
    name = Path(filename or "chapter.pdf").name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="Upload a PDF chapter.")
    return name


def _store_pdf(filename: str, payload: bytes, grade: str, subject: str, strict_layout: str) -> dict:
    limit = settings.max_pdf_size_mb * 1024 * 1024
    if len(payload) > limit:
        raise HTTPException(status_code=413, detail=f"The PDF is larger than {settings.max_pdf_size_mb} MB.")
    if not payload.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="The file is not a PDF.")
    job_id = "job_" + secrets.token_hex(8)
    workspace = settings.temp_work_dir / job_id
    input_dir = workspace / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = input_dir / "chapter.pdf"
    pdf_path.write_bytes(payload)
    try:
        inspected = pdf_extractor.inspect_pdf(pdf_path)
    except PdfRejected as exc:
        pdf_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if inspected["page_count"] > settings.max_pdf_pages:
        pdf_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=422,
            detail=f"This PDF has {inspected['page_count']} pages. The limit is {settings.max_pdf_pages} for one chapter.",
        )
    repository.create_job(
        {
            "id": job_id,
            "grade": grade,
            "subject": subject,
            "chapter_name": inspected["chapter_title"],
            "detected_chapter_name": inspected["chapter_title"],
            "chapter_number": inspected["chapter_number"],
            "filename": filename,
            "size_bytes": len(payload),
            "page_count": inspected["page_count"],
            "status": "draft",
            "created_at": repository.utc_now(),
            "workspace": str(workspace),
            "generation_mode": settings.generation_mode,
            "warnings_json": json.dumps([{"message": item, "severity": "low"} for item in inspected["warnings"]]),
            "strict_layout": 0 if strict_layout.strip().lower() in {"0", "false", "off"} else 1,
        }
    )
    repository.add_event(job_id, f"Detected chapter “{inspected['chapter_title'] or 'unknown'}”.", stage_id="upload")
    refresh(job_id)
    return snapshot(job_id)


@router.patch("/{job_id}")
def update_chapter(job_id: str, patch: ChapterPatch) -> dict:
    job = _job_or_404(job_id)
    if job["status"] not in {"draft", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="The chapter name can be changed before generation starts.")
    repository.update_job(job_id, chapter_name=patch.chapter_name.strip())
    return snapshot(job_id)


@router.post("/{job_id}/start")
def start_job(job_id: str) -> dict:
    job = _job_or_404(job_id)
    if job["status"] not in {"draft", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="This job cannot be started from its current state.")
    if not (job.get("chapter_name") or "").strip():
        raise HTTPException(status_code=422, detail="Confirm the chapter name before generating.")
    try:
        manager.start(job_id, action="read-chapter")
    except JobBusy as exc:
        raise HTTPException(status_code=409, detail=f"Another generation is already running ({exc}).") from exc
    repository.add_event(job_id, "Generation started.", stage_id="extract")
    return snapshot(job_id)


@router.post("/{job_id}/generate")
def generate_topics(job_id: str, selection: TopicSelection) -> dict:
    job = _job_or_404(job_id)
    if job["status"] not in {"ready", "failed", "completed_with_warnings"}:
        raise HTTPException(status_code=409, detail="Choose topics after the chapter analysis has finished.")
    topic_ids = [item.strip() for item in selection.topic_ids if item.strip()]
    if not topic_ids:
        raise HTTPException(status_code=422, detail="Select at least one topic.")
    known = {topic["topic_id"] for topic in repository.list_topics(job_id)}
    unknown = [item for item in topic_ids if item not in known]
    if unknown:
        raise HTTPException(status_code=422, detail="One of the selected topics is not in this chapter.")
    try:
        manager.start(job_id, topic_ids=topic_ids, action="generate", topic_label=", ".join(topic_ids))
    except JobBusy as exc:
        raise HTTPException(status_code=409, detail=f"Another generation is already running ({exc}).") from exc
    repository.add_event(job_id, f"Generating {len(topic_ids)} selected topic{'s' if len(topic_ids) != 1 else ''}.", stage_id="content")
    return snapshot(job_id)


@router.get("/active")
def active() -> dict:
    job = repository.active_job()
    return {"job_id": job["id"] if job else None}


@router.get("/{job_id}")
def get_job(job_id: str) -> dict:
    _job_or_404(job_id)
    return snapshot(job_id)


@router.get("/{job_id}/summary")
def summary(job_id: str) -> dict:
    job = _job_or_404(job_id)
    analysis_path = Path(job["workspace"]) / "analysis" / "chapter_analysis.json"
    if not analysis_path.exists():
        raise HTTPException(status_code=409, detail="Chapter analysis is not ready yet.")
    analysis = chapter_analyser.load_analysis(analysis_path)
    topics = []
    approved = human = revision = passed = failed = 0
    for topic in analysis.topics:
        review_path = Path(job["workspace"]) / "reviews" / f"{topic.id}.json"
        report_path = Path(job["workspace"]) / "reports" / f"{topic.id}.json"
        review_status = ""
        qa_status = ""
        if review_path.exists():
            review_status = json.loads(review_path.read_text(encoding="utf-8")).get("status", "")
        if report_path.exists():
            qa_status = json.loads(report_path.read_text(encoding="utf-8")).get("status", "")
        approved += review_status == "APPROVED"
        human += review_status == "HUMAN_REVIEW_REQUIRED"
        revision += review_status == "NEEDS_REVISION"
        passed += qa_status in {"passed", "passed_with_skips"}
        failed += qa_status == "failed"
        topics.append(
            {
                "id": topic.id,
                "title": topic.title,
                "pages": topic.printed_pages or topic.pages,
                "review_status": review_status,
                "qa_status": qa_status,
            }
        )
    return {
        "chapter_title": analysis.chapter_title,
        "grade": analysis.grade,
        "subject": analysis.subject,
        "objectives": analysis.objectives,
        "topic_count": len(analysis.topics),
        "lesson_count": sum(1 for topic in topics if (Path(job["workspace"]) / "html" / topic["id"] / "lesson.html").exists()),
        "review": {"approved": approved, "human_review": human, "needs_revision": revision},
        "qa": {"passed": passed, "failed": failed},
        "warnings": analysis.warnings,
        "topics": topics,
        "download_ready": snapshot(job_id).get("download_ready", False),
        "usage": snapshot(job_id).get("usage"),
    }


@router.get("/{job_id}/events")
async def events(job_id: str, request: Request):
    _job_or_404(job_id)

    async def stream():
        import asyncio

        last = 0
        idle = 0
        while idle < 900:
            if await request.is_disconnected():
                break
            batch = repository.events_after(job_id, last)
            if batch:
                idle = 0
                for event in batch:
                    last = event["id"]
                    yield f"data: {json.dumps(event)}\n\n"
            else:
                idle += 1
                job = repository.get_job(job_id)
                if job and job["status"] in {"completed", "completed_with_warnings", "failed", "cancelled", "ready"}:
                    yield f"data: {json.dumps({'type': 'done', 'status': job['status']})}\n\n"
                    break
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/{job_id}/retry")
def retry(job_id: str) -> dict:
    job = _job_or_404(job_id)
    if job["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only a failed job can be retried.")
    topic_ids, stage = retry_target(job_id)
    workspace = Path(job["workspace"])
    if stage in {None, "content"}:
        for topic_id in topic_ids or []:
            (workspace / "content" / f"{topic_id}.json").unlink(missing_ok=True)
    for topic_id in topic_ids or []:
        repository.update_topic(job_id, topic_id, status="in_progress", detail="Retrying")
        if stage:
            repository.set_topic_stage(job_id, topic_id, stage, "in_progress", "Retrying this step")
    repository.update_job(job_id, error=None, eta_seconds=None)
    try:
        manager.start(job_id, resume_stage=stage, topic_ids=topic_ids, action="retry", topic_label=", ".join(topic_ids or []))
    except JobBusy as exc:
        raise HTTPException(status_code=409, detail=f"Another generation is already running ({exc}).") from exc
    repository.add_event(job_id, f"Retrying from {stage or 'the failed step'}.", stage_id=stage)
    return snapshot(job_id)


@router.post("/{job_id}/cancel")
def cancel(job_id: str) -> dict:
    job = _job_or_404(job_id)
    if job["status"] not in {"running", "queued"}:
        raise HTTPException(status_code=409, detail="This job is not running.")
    if not manager.cancel(job_id):
        raise HTTPException(status_code=409, detail="This running job cannot be cancelled from this process.")
    return snapshot(job_id)


@router.get("/{job_id}/download")
def download(job_id: str):
    job = _job_or_404(job_id)
    archive = Path(job["workspace"]) / "final-output.zip"
    if not archive.exists():
        raise HTTPException(status_code=409, detail="The chapter ZIP is not ready.")
    filename = f"LearnLI-Grade{job['grade']}-{job['subject']}-{_safe_download(job['chapter_name'] or 'chapter')}.zip"
    return FileResponse(archive, media_type="application/zip", filename=filename)


@router.get("/{job_id}/topics/{topic_id}/download")
def download_topic(job_id: str, topic_id: str):
    job = _job_or_404(job_id)
    topic_id = require_topic_id(topic_id)
    from pipeline import package_builder

    analysis_path = Path(job["workspace"]) / "analysis" / "chapter_analysis.json"
    if not analysis_path.exists():
        raise HTTPException(status_code=409, detail="The topic is not ready.")
    analysis = chapter_analyser.load_analysis(analysis_path)
    if not any(topic.id == topic_id for topic in analysis.topics):
        raise HTTPException(status_code=404, detail="Topic not found.")
    archive = package_builder.zip_topic(Path(job["workspace"]), analysis, topic_id)
    topic = next(item for item in analysis.topics if item.id == topic_id)
    return FileResponse(archive, media_type="application/zip", filename=f"{_safe_download(topic.title)}.zip")


@router.get("/{job_id}/preview/{topic_id}")
def preview(job_id: str, topic_id: str):
    job = _job_or_404(job_id)
    topic_id = require_topic_id(topic_id)
    lesson = Path(job["workspace"]) / "html" / topic_id / "lesson.html"
    if not lesson.exists():
        raise HTTPException(status_code=404, detail="The lesson preview is not ready.")
    return FileResponse(
        lesson,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:;",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{job_id}")
def delete(job_id: str) -> dict:
    job = _job_or_404(job_id)
    if job["status"] in {"running", "queued"}:
        manager.cancel(job_id)
    workspace = Path(job["workspace"])
    if workspace.exists():
        import shutil

        shutil.rmtree(workspace, ignore_errors=True)
    repository.delete_job(job_id)
    return {"deleted": job_id}


def _job_or_404(job_id: str) -> dict:
    require_job_id(job_id)
    job = repository.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


def _safe_download(value: str) -> str:
    cleaned = "".join(character if character.isalnum() or character in {" ", "-", "_"} else "-" for character in value)
    return " ".join(cleaned.split())[:80] or "lesson"
