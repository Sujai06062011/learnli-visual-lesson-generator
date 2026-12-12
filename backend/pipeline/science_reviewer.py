"""Ask OpenAI to review the lesson. A high-severity issue cannot stay approved."""

from __future__ import annotations

import json
from pathlib import Path

from schemas.models import LessonContent, ReviewStatus, ScienceReview, Severity, Storyboard, TopicOutline
from schemas.openai_models import LessonRepair
from services.openai_client import complete

_REVIEW = """You are the scientific reviewer for a CBSE visual lesson.

Compare the lesson and the storyboard with the extracted teaching text. Check equations, the direction of any electron or ion motion, labels, and whether an experiment described in a scene is actually in the extract.

Reject a lesson whose introduction or heading is an exercise question, a question number, or text from the neighbouring section.
Reject a storyboard that uses one generic apparatus for different devices, or that repeats the same scene for substeps that teach different ideas.
Reject a scene whose only change is a fade when the concept needs something to move.
When a visuals field is present, compare each picture with its substep. Reject a generic cell standing in for a dry cell, mercury cell, lead storage battery, or any other device the lesson names.

Return APPROVED only when no high-severity issue remains.
Return NEEDS_REVISION when a specific correction can fix the lesson.
Return HUMAN_REVIEW_REQUIRED when the extract is too thin to decide, or a flat picture cannot honestly show a 3D interaction the topic requires.

Every issue needs a severity, the topic id, the substep id when it applies, and a suggested correction. Use 0 for source_page when you cannot name one.
Do not approve a lesson that adds an equation, a voltage, or an observation the extract does not support."""

_REPAIR = """Correct the lesson and storyboard using the review issues.

Change only what the issues require. Keep 3 main steps and 9 substeps with the same ids. Do not add science the extracted topic does not support. Return the full corrected lesson and storyboard."""

_REPAIR_FLEXIBLE = """Correct the lesson and storyboard using the review issues.

Change only what the issues require. Keep the same main steps and the same substep ids. Do not add or remove a step. Do not add science the extracted topic does not support. Return the full corrected lesson and storyboard."""


def review(
    topic: TopicOutline,
    lesson: LessonContent,
    storyboard: Storyboard,
    attempts: int = 1,
    visual_notes: str = "",
) -> ScienceReview:
    payload = json.dumps(
        {
            "topic": topic.model_dump(),
            "lesson": lesson.model_dump(),
            "storyboard": storyboard.model_dump(),
            "attempt": attempts,
            "visuals": visual_notes[:20000],
        },
        ensure_ascii=True,
    )[:80000]
    report = complete("scientific-review", ScienceReview, _REVIEW, payload, topic=topic.title)
    report.topic_id = topic.id
    report.attempts = attempts
    serious = [issue for issue in report.issues if issue.severity == Severity.high]
    if report.status == ReviewStatus.approved and serious:
        report.status = ReviewStatus.needs_revision
        report.notes.append("High-severity issues were returned with an approval. The approval was not accepted.")
    return report


def repair(
    topic: TopicOutline,
    lesson: LessonContent,
    storyboard: Storyboard,
    report: ScienceReview,
    *,
    strict: bool = True,
) -> tuple[LessonContent, Storyboard]:
    payload = json.dumps(
        {
            "topic": topic.model_dump(),
            "lesson": lesson.model_dump(),
            "storyboard": storyboard.model_dump(),
            "issues": [issue.model_dump() for issue in report.issues],
        },
        ensure_ascii=True,
    )[:80000]
    corrected = complete("scientific-repair", LessonRepair, _REPAIR if strict else _REPAIR_FLEXIBLE, payload, topic=topic.title)
    corrected.lesson.topic_id = topic.id
    corrected.lesson.generation_mode = "openai"
    corrected.storyboard.topic_id = topic.id
    return corrected.lesson, corrected.storyboard


def save_review(report: ScienceReview, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")


def load_review(path: Path) -> ScienceReview:
    return ScienceReview.model_validate(json.loads(path.read_text(encoding="utf-8")))
