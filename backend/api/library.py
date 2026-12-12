"""Saved chapters and lesson files copied to Supabase."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from api.deps import authorize
from config import settings
from database import repository
from schemas.models import ChapterAnalysis
from services import archive
from services.job_manager import JobBusy, manager
from services.library_run import open_saved_topic
from services.progress_manager import snapshot

router = APIRouter(prefix="/library", dependencies=[Depends(authorize)])


class TopicRun(BaseModel):
    topic_keys: list[str] = Field(min_length=1, max_length=20)
    rerun: bool = False
    strict_layout: bool = True

@router.get("")
def saved(grade: str = Query(...), subject: str = Query(...), board: str = Query("cbse")) -> dict:
    grade = _label(grade, "grade")
    subject = _label(subject, "subject")
    board = _label(board, "board")
    if not settings.archive_enabled:
        return {"enabled": False, "chapters": []}
    try:
        chapters = archive.list_chapters(grade, subject, board)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The saved chapter library could not be read.") from exc
    return {"enabled": True, "chapters": chapters}


@router.post("/chapters/{chapter_id}/generate")
def generate_saved(chapter_id: str, body: TopicRun) -> dict:
    if not settings.archive_enabled:
        raise HTTPException(status_code=404, detail="The library is not configured.")
    active = repository.active_job()
    if active:
        raise HTTPException(status_code=409, detail=f"Another generation is already running ({active['id']}).")
    try:
        chapter = archive.get_chapter(chapter_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The saved chapter could not be read.") from exc
    if chapter is None:
        raise HTTPException(status_code=404, detail="That chapter is not in the library.")
    if not chapter.get("analysis_path"):
        raise HTTPException(status_code=409, detail="This chapter has no saved analysis. Add the PDF once.")
    try:
        raw, _, _ = archive.download(chapter["analysis_path"])
        analysis = ChapterAnalysis.model_validate(json.loads(raw))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The saved chapter analysis could not be read.") from exc
    pdf = _saved_pdf(chapter.get("pdf_path"))
    if body.rerun:
        for topic_key in body.topic_keys:
            try:
                archive.reset_topic_progress(chapter["analysis_path"], topic_key)
            except Exception:
                pass
        checkpoints = {}
    else:
        checkpoints = {
            topic_key: archive.fetch_checkpoint(chapter["analysis_path"], topic_key) for topic_key in body.topic_keys
        }
    try:
        job_id, topic_ids, resume = open_saved_topic(
            chapter,
            analysis,
            body.topic_keys,
            pdf,
            rerun=body.rerun,
            checkpoints=checkpoints,
            strict_layout=body.strict_layout,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        titles = [topic.title for topic in analysis.topics if topic.id in set(topic_ids)]
        manager.start(
            job_id,
            resume_stage=None if body.rerun else resume,
            topic_ids=topic_ids,
            replace=body.rerun,
            action="rerun" if body.rerun else "generate",
            topic_label=", ".join(titles),
        )
    except JobBusy as exc:
        raise HTTPException(status_code=409, detail=f"Another generation is already running ({exc}).") from exc
    return snapshot(job_id)


@router.get("/file")
def file(path: str = Query(...)) -> Response:
    if not settings.archive_enabled:
        raise HTTPException(status_code=404, detail="The library is not configured.")
    try:
        content, media, name = archive.download(path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The saved file could not be downloaded.") from exc
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _saved_pdf(path: str | None) -> bytes | None:
    if not path:
        return None
    try:
        content, _, _ = archive.download(path)
    except Exception:
        return None
    return content


def _label(value: str, name: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 80 or any(character in cleaned for character in "/\\"):
        raise HTTPException(status_code=422, detail=f"Choose a valid {name}.")
    return cleaned
