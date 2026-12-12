"""Open one topic from a chapter that is already saved.

The PDF is not extracted again. The saved chapter analysis is copied into a
new workspace, and only the chosen topic is generated.
"""

from __future__ import annotations

import secrets

from config import settings
from database import repository
from schemas.models import ChapterAnalysis
from services.archive import place_checkpoint, resume_stage
from services.progress_manager import refresh
from services.textutil import slug

_KEPT = ("extract", "analyse", "topics")
_TOPIC_ORDER = ("content", "storyboard", "review", "svg", "html", "technical", "browser")
_STEP_LABEL = {
    "content": "the lesson text",
    "storyboard": "the storyboard",
    "review": "the scientific review",
    "svg": "the pictures",
    "html": "the lesson file",
    "technical": "the technical check",
    "browser": "the browser check",
}


def topic_ids_for(analysis: ChapterAnalysis, topic_keys: list[str]) -> list[str]:
    wanted = {key.strip() for key in topic_keys if key and key.strip()}
    chosen: list[str] = []
    for topic in analysis.topics:
        if topic.id in wanted or slug(topic.id) in wanted:
            chosen.append(topic.id)
    return chosen


def open_saved_topic(
    chapter: dict,
    analysis: ChapterAnalysis,
    topic_keys: list[str],
    pdf: bytes | None,
    *,
    rerun: bool,
    checkpoints: dict[str, dict[str, bytes]] | None = None,
    strict_layout: bool = True,
) -> tuple[str, list[str], str]:
    topic_ids = topic_ids_for(analysis, topic_keys)
    if not topic_ids:
        raise ValueError("That topic is not in the saved chapter.")
    job_id = "job_" + secrets.token_hex(8)
    workspace = settings.temp_work_dir / job_id
    (workspace / "analysis").mkdir(parents=True)
    (workspace / "analysis" / "chapter_analysis.json").write_text(
        analysis.model_dump_json(indent=2),
        encoding="utf-8",
    )
    if pdf:
        (workspace / "input").mkdir(parents=True, exist_ok=True)
        (workspace / "input" / "chapter.pdf").write_bytes(pdf)
    grade = str(analysis.grade or chapter.get("grade") or "")
    subject = str(analysis.subject or chapter.get("subject") or "")
    filename = str(chapter.get("source_filename") or "chapter.pdf")
    repository.create_job(
        {
            "id": job_id,
            "grade": grade,
            "subject": subject,
            "chapter_name": analysis.chapter_title,
            "detected_chapter_name": analysis.chapter_title,
            "chapter_number": analysis.chapter_number,
            "filename": filename,
            "size_bytes": len(pdf or b""),
            "page_count": chapter.get("page_count") or 0,
            "status": "ready",
            "created_at": repository.utc_now(),
            "workspace": str(workspace),
            "generation_mode": settings.generation_mode,
            "warnings_json": "[]",
            "strict_layout": 1 if strict_layout else 0,
        }
    )
    repository.replace_topics(job_id, [{"id": topic.id, "title": topic.title} for topic in analysis.topics])
    for stage_id in _KEPT:
        repository.set_stage(job_id, stage_id, "completed", "Kept from the saved chapter", fraction=1)
    selected = [topic for topic in analysis.topics if topic.id in set(topic_ids)]
    resume = "content"
    saved = checkpoints or {}
    if not rerun and len(selected) == 1:
        topic = selected[0]
        files = saved.get(topic.id) or saved.get(slug(topic.id)) or {}
        if files:
            place_checkpoint(workspace, topic.id, files)
            resume = resume_stage(set(files))
            _keep_finished_steps(job_id, topic.id, resume)
    titles = ", ".join(topic.title for topic in selected)
    if rerun:
        message = f"Re-running {titles}. This topic starts again from the lesson text."
    elif resume == "content":
        message = f"Generating {titles} from the saved chapter. The PDF is not read again."
    else:
        message = f"Continuing {titles} from {_STEP_LABEL.get(resume, 'the next step')}."
    repository.add_event(job_id, message, stage_id="topics")
    repository.update_job(job_id, status="ready", current_stage=resume)
    refresh(job_id)
    return job_id, topic_ids, resume


def _keep_finished_steps(job_id: str, topic_id: str, resume: str) -> None:
    for stage_id in _TOPIC_ORDER:
        if stage_id == resume:
            break
        repository.set_topic_stage(job_id, topic_id, stage_id, "completed", "Kept from the saved topic")
        repository.set_stage(job_id, stage_id, "completed", "Kept from the saved topic", fraction=1)
