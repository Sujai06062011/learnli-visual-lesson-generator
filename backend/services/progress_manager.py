"""Percent complete is derived from finished stages and finished topics."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from database import repository
from pipeline.usage import summarize
from schemas.models import STAGE_SPECS, STAGE_WEIGHTS, TOPIC_STAGE_IDS


def combined_stage_status(statuses: list[str]) -> str:
    """A topic that has not started does not make the column look like it is running."""
    if any(item == "failed" for item in statuses):
        return "failed"
    if any(item == "in_progress" for item in statuses):
        return "in_progress"
    started = [item for item in statuses if item != "pending"]
    if not started:
        return "pending"
    if all(item in {"completed", "skipped", "needs_revision"} for item in started):
        return "needs_revision" if "needs_revision" in started else "completed"
    return "pending"


def _display_status(topic: dict, status: str, stage_id: str = "") -> str:
    """A finished lesson should not keep an earlier check looking like the job stopped."""
    if topic.get("status") != "completed":
        return status
    if status == "needs_revision":
        return "completed"
    if status == "failed" and stage_id == "technical":
        return "completed"
    return status


def _shown_stage_status(stage: dict, topics: list[dict]) -> str:
    if stage["stage_id"] not in TOPIC_STAGE_IDS:
        return stage["status"]
    per_topic = []
    for topic in topics:
        match = next((row for row in topic["stages"] if row["stage_id"] == stage["stage_id"]), None)
        status = match["status"] if match else "pending"
        per_topic.append(_display_status(topic, status, stage["stage_id"]))
    if not any(item != "pending" for item in per_topic):
        return stage["status"]
    return combined_stage_status(per_topic)


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def refresh(job_id: str) -> dict:
    job = repository.get_job(job_id)
    if job is None:
        return {}
    stages = repository.list_stages(job_id)
    topics = repository.list_topics(job_id)
    topic_count = max(len(topics), 1)
    done_statuses = {"completed", "skipped", "needs_revision"}
    percentage = 0.0
    current_stage = job.get("current_stage") or ""
    current_topic = job.get("current_topic")
    for stage in stages:
        weight = STAGE_WEIGHTS[stage["stage_id"]]
        if stage["stage_id"] not in TOPIC_STAGE_IDS:
            if stage["status"] in done_statuses:
                percentage += weight
            elif stage["status"] == "in_progress":
                percentage += weight * max(0.05, min(0.95, stage.get("fraction") or 0))
                current_stage = stage["stage_id"]
        else:
            finished = 0
            active = 0
            for topic in topics:
                match = next((item for item in topic["stages"] if item["stage_id"] == stage["stage_id"]), None)
                if match and match["status"] in done_statuses:
                    finished += 1
                elif match and match["status"] == "in_progress":
                    active += 1
            if topics:
                percentage += weight * ((finished + 0.5 * active) / topic_count)
            if stage["status"] == "in_progress":
                current_stage = stage["stage_id"]
    package_done = any(stage["stage_id"] == "package" and stage["status"] == "completed" for stage in stages)
    topics_open = any(topic["status"] in {"pending", "in_progress", "failed"} for topic in topics)
    if not package_done or topics_open:
        percentage = min(percentage, 99)
    else:
        percentage = 100
    completed_count = sum(1 for stage in stages if stage["status"] in done_statuses)
    eta = None
    started = _parse(job.get("started_at"))
    if job.get("status") in {"failed", "cancelled"}:
        started = None
    if started and completed_count >= 3 and 8 <= percentage < 100:
        elapsed = (datetime.now(timezone.utc) - started).total_seconds()
        if elapsed > 1:
            eta = int(elapsed * (100 - percentage) / percentage)
    repository.update_job(
        job_id,
        percentage=round(percentage, 1),
        current_stage=current_stage,
        current_topic=current_topic,
        eta_seconds=eta,
    )
    updated = repository.get_job(job_id)
    return updated or {}


def snapshot(job_id: str) -> dict:
    job = repository.get_job(job_id)
    if job is None:
        return {}
    stages = repository.list_stages(job_id)
    topics = repository.list_topics(job_id)
    names = {spec[0]: spec[1] for spec in STAGE_SPECS}
    return {
        "job_id": job["id"],
        "grade": job["grade"],
        "subject": job["subject"],
        "chapter_name": job["chapter_name"] or job["detected_chapter_name"] or "",
        "detected_chapter_name": job["detected_chapter_name"] or "",
        "chapter_number": job["chapter_number"],
        "filename": job["filename"],
        "size_bytes": job["size_bytes"],
        "page_count": job["page_count"],
        "status": job["status"],
        "percentage": job["percentage"],
        "current_stage": job["current_stage"],
        "current_stage_name": names.get(job["current_stage"] or "", ""),
        "current_topic": job["current_topic"],
        "started_at": job["started_at"],
        "created_at": job["created_at"],
        "finished_at": job["finished_at"],
        "eta_seconds": job["eta_seconds"],
        "generation_mode": job["generation_mode"],
        "download_ready": (Path(job["workspace"]) / "final-output.zip").exists() and job["status"] not in {"running", "queued"},
        "usage": summarize(Path(job["workspace"]) / "openai-calls.jsonl"),
        "warnings": job["warnings"],
        "error": job["error"],
        "stages": [
            {
                "id": stage["stage_id"],
                "name": stage["name"],
                "status": _shown_stage_status(stage, topics),
                "detail": stage["detail"],
                "error": stage["error"],
                "skip_reason": stage["skip_reason"],
            }
            for stage in stages
        ],
        "topics": [
            {
                "id": topic["topic_id"],
                "title": topic["title"],
                "status": topic["status"],
                "detail": topic["detail"],
                "review_status": topic["review_status"],
                "qa_status": topic["qa_status"],
                "stages": [
                    {**row, "status": _display_status(topic, row["status"], row["stage_id"])}
                    for row in topic["stages"]
                ],
            }
            for topic in topics
        ],
        "events": [
            {
                "id": event["id"],
                "level": event["level"],
                "message": event["message"],
                "stage_id": event["stage_id"],
                "topic_id": event["topic_id"],
                "created_at": event["created_at"],
            }
            for event in repository.recent_events(job_id)
        ],
    }
