"""Decide where a failed job should continue."""

from __future__ import annotations

from database import repository


def retry_target(job_id: str) -> tuple[list[str] | None, str | None]:
    """Resume the topic that stopped, instead of identifying the chapter again."""
    for topic in repository.list_topics(job_id):
        if topic["status"] not in {"in_progress", "failed"}:
            continue
        stage = None
        for row in topic.get("stages") or []:
            if row["status"] in {"in_progress", "failed"}:
                stage = row["stage_id"]
        return [topic["topic_id"]], stage
    for stage in repository.list_stages(job_id):
        if stage["status"] == "failed":
            return None, stage["stage_id"]
    return None, None
