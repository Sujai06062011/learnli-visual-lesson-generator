"""Ask OpenAI for the 3×3 lesson. Python checks the shape and saves the file."""

from __future__ import annotations

import json
from pathlib import Path

from schemas.models import ChapterAnalysis, LessonContent, TopicOutline
from services.openai_client import complete

_INSTRUCTIONS = """You write one visual lesson for a CBSE Grade 11 or 12 class.

Use only the supplied topic and the extracted excerpts. Keep the scientific meaning of the extract.

Return exactly 3 main steps, each with exactly 3 substeps. Substep ids must be 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 3.1, 3.2, 3.3, in that order.

Each substep needs a heading and a student-facing description of at least two sentences. Also fill the teacher explanation, the observation, the principle, and the source pages.

The equation text may contain only relations present in the topic equations or the excerpts. If the extract does not isolate an equation, say so in equation_text and do not invent one.

Define only symbols that appear in that equation text. Add a real-world application and a misconception only when the extract supports them."""


def generate(topic: TopicOutline, analysis: ChapterAnalysis) -> LessonContent:
    payload = _payload(topic, analysis)
    lesson = complete("lesson-content", LessonContent, _INSTRUCTIONS, payload, topic=topic.title)
    lesson.topic_id = topic.id
    lesson.title = topic.title
    lesson.generation_mode = "openai"
    errors = _shape_errors(lesson)
    if errors:
        lesson = complete(
            "lesson-content-correction",
            LessonContent,
            _INSTRUCTIONS,
            payload + "\n\nThe previous lesson was rejected:\n- " + "\n- ".join(errors) + "\nReturn a corrected lesson.",
            topic=topic.title,
        )
        lesson.topic_id = topic.id
        lesson.title = topic.title
        lesson.generation_mode = "openai"
        errors = _shape_errors(lesson)
    if errors:
        raise RuntimeError(f"OpenAI lesson content for {topic.title} is still invalid: {'; '.join(errors)}")
    return lesson


def save_lesson(lesson: LessonContent, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lesson.model_dump_json(indent=2), encoding="utf-8")


def load_lesson(path: Path) -> LessonContent:
    return LessonContent.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _payload(topic: TopicOutline, analysis: ChapterAnalysis) -> str:
    return json.dumps(
        {
            "grade": analysis.grade,
            "subject": analysis.subject,
            "chapter": analysis.chapter_title,
            "topic": topic.model_dump(),
        },
        ensure_ascii=True,
    )[:80000]


def _shape_errors(lesson: LessonContent) -> list[str]:
    errors: list[str] = []
    if len(lesson.steps) != 3:
        errors.append(f"expected 3 main steps, received {len(lesson.steps)}")
    expected = [f"{step}.{sub}" for step in range(1, 4) for sub in range(1, 4)]
    found: list[str] = []
    for step in lesson.steps:
        if len(step.substeps) != 3:
            errors.append(f"{step.title} has {len(step.substeps)} substeps")
        for substep in step.substeps:
            found.append(substep.id)
            if len(substep.heading.strip()) < 3:
                errors.append(f"{substep.id} has no heading")
            if len(substep.description.strip()) < 40:
                errors.append(f"{substep.id} explanation is too short")
    if found != expected:
        errors.append(f"substep ids must be {expected}")
    if not lesson.equation_text.strip():
        errors.append("equation_text is empty")
    return errors
