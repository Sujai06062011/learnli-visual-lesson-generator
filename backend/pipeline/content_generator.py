"""Ask OpenAI for the 3×3 lesson. Python checks the shape and saves the file."""

from __future__ import annotations

import json
import re
from pathlib import Path

from schemas.models import ChapterAnalysis, LessonContent, TopicOutline
from services.openai_client import complete

_INSTRUCTIONS = """You write one visual lesson for a CBSE Grade 11 or 12 class.

Use only the teaching text for this topic. Keep its scientific meaning and its place in the chapter. Do not pull in the neighbouring section to fill a step.

Return exactly 3 main steps, each with exactly 3 substeps. Substep ids must be 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 3.1, 3.2, 3.3, in that order. The nine substeps must move from the idea, to how it works, to what the student can observe or calculate.

Every heading is a short conceptual title, such as "Electron flow in the external circuit". A heading must not be a question number, an exercise question, or the first words of a question. The first substep is the introduction to the concept, not a problem to solve.

Each description is at least two student-facing sentences. Also fill the teacher explanation, the observation, the principle, and the source pages.

The equation text may contain only relations present in the topic equations or the teaching excerpts. If the extract does not isolate an equation, say so in equation_text and do not invent one.

If the teaching text cannot support a ninth distinct point, say what is missing in that substep's teacher_explanation and stay inside the source. Do not invent an observation.

Define only symbols that appear in that equation text."""

_QUESTION_HEADING = re.compile(
    r"^\s*(?:\d{1,2}\.\d{1,2}\s+)?(arrange|calculate|can you|consider|consult|define|depict|explain how|find|given the|how|predict|suggest|what|which|why|write)\b",
    re.I,
)


def generate(topic: TopicOutline, analysis: ChapterAnalysis, guidance: str = "") -> LessonContent:
    payload = _payload(topic, analysis)
    if guidance.strip():
        payload = guidance.strip() + "\n\n" + payload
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
            heading = substep.heading.strip()
            if len(heading) < 3:
                errors.append(f"{substep.id} has no heading")
            if _QUESTION_HEADING.match(heading) or _QUESTION_HEADING.match(substep.description.strip()):
                errors.append(f"{substep.id} uses an exercise question as teaching content")
            if len(substep.description.strip()) < 40:
                errors.append(f"{substep.id} explanation is too short")
        if _QUESTION_HEADING.match(step.title.strip()):
            errors.append(f"main step '{step.title}' is an exercise question")
    if found != expected:
        errors.append(f"substep ids must be {expected}")
    if not lesson.equation_text.strip():
        errors.append("equation_text is empty")
    return errors
