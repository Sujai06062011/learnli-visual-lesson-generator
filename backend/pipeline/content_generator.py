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

# A teaching sentence often starts with "what", "how", "why", or "define".
# Only a numbered exercise, or a heading that is itself a question, is rejected.
_EXERCISE_NUMBER = re.compile(r"^\s*(?:(?:question|q)\.?\s*)?\d{1,2}(?:\.\d{1,2})+\s+", re.I)
_QUESTION_OPENER = re.compile(
    r"^(?:"
    r"what(?:\s+(?:is|are|does|do|happens))?|"
    r"how(?:\s+(?:does|do|can|is|are))?|"
    r"why(?:\s+(?:does|do|is|are|can))?|"
    r"which|define|calculate|find|arrange|can you|consider|consult|depict|explain how|given the|predict|suggest|write"
    r")\b",
    re.I,
)


_FLEXIBLE = """You write one visual lesson for a CBSE Grade 11 or 12 biology class.

Use only the teaching text for this topic. Keep its scientific meaning and its place in the chapter. Do not pull in the neighbouring section to fill a step.

Return 4 to 8 main steps. Each main step has 2, 3, or 4 substeps. The lesson has at most 20 substeps. Name each main step from a heading already in the topic. If the text supports fewer sections, return fewer. Do not invent a section to reach a quota.

Number substep ids in order: 1.1, 1.2, then 2.1, and so on. Each substep is one idea the teaching text supports, with at least two student-facing sentences. Also fill the teacher explanation, the observation, the principle, and the source pages.

A heading must not be a question number or an exercise question. The first substep introduces the idea.

If the extract isolates no equation, say that in equation_text. Do not invent one. Define only symbols that appear in that equation text."""


def generate(topic: TopicOutline, analysis: ChapterAnalysis, guidance: str = "", *, strict: bool = True) -> LessonContent:
    payload = _payload(topic, analysis)
    if guidance.strip():
        payload = guidance.strip() + "\n\n" + payload
    instructions = _INSTRUCTIONS if strict else _FLEXIBLE
    lesson = complete("lesson-content", LessonContent, instructions, payload, topic=topic.title)
    lesson.topic_id = topic.id
    lesson.title = topic.title
    lesson.generation_mode = "openai"
    errors = _remaining(lesson, strict)
    if _structural(errors):
        lesson = complete(
            "lesson-content-correction",
            LessonContent,
            instructions,
            payload + "\n\nThe previous lesson was rejected:\n- " + "\n- ".join(errors) + "\nReturn a corrected lesson.",
            topic=topic.title,
        )
        lesson.topic_id = topic.id
        lesson.title = topic.title
        lesson.generation_mode = "openai"
        errors = _remaining(lesson, strict)
    if errors:
        raise RuntimeError(f"OpenAI lesson content for {topic.title} is still invalid: {'; '.join(errors)}")
    return lesson


def _remaining(lesson: LessonContent, strict: bool) -> list[str]:
    errors = _shape_errors(lesson) if strict else _flexible_errors(lesson)
    if errors and not _structural(errors):
        _retitle_exercises(lesson)
        errors = _shape_errors(lesson) if strict else _flexible_errors(lesson)
    return errors


def _structural(errors: list[str]) -> list[str]:
    return [error for error in errors if "exercise question" not in error]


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
            if _looks_like_exercise(heading):
                errors.append(f"{substep.id} uses an exercise question as teaching content")
            if len(substep.description.strip()) < 40:
                errors.append(f"{substep.id} explanation is too short")
        if _looks_like_exercise(step.title):
            errors.append(f"main step '{step.title}' is an exercise question")
    if found != expected:
        errors.append(f"substep ids must be {expected}")
    if not lesson.equation_text.strip():
        errors.append("equation_text is empty")
    return errors


def _flexible_errors(lesson: LessonContent) -> list[str]:
    errors: list[str] = []
    if not 4 <= len(lesson.steps) <= 8:
        errors.append(f"expected 4 to 8 main steps, received {len(lesson.steps)}")
    expected: list[str] = []
    total = 0
    for index, step in enumerate(lesson.steps, start=1):
        count = len(step.substeps)
        total += count
        if count < 2 or count > 4:
            errors.append(f"{step.title} has {count} substeps")
        if _looks_like_exercise(step.title):
            errors.append(f"main step '{step.title}' is an exercise question")
        for sub_index, substep in enumerate(step.substeps, start=1):
            ident = f"{index}.{sub_index}"
            expected.append(ident)
            heading = substep.heading.strip()
            if substep.id != ident:
                errors.append(f"{substep.id} should be {ident}")
            if len(heading) < 3:
                errors.append(f"{ident} has no heading")
            if _looks_like_exercise(heading):
                errors.append(f"{ident} uses an exercise question as teaching content")
            if len(substep.description.strip()) < 40:
                errors.append(f"{ident} explanation is too short")
    if total > 20:
        errors.append(f"expected at most 20 substeps, received {total}")
    if not lesson.equation_text.strip():
        errors.append("equation_text is empty")
    return errors


def _looks_like_exercise(text: str) -> bool:
    value = " ".join(text.split())
    if not value:
        return False
    numbered = _EXERCISE_NUMBER.match(value)
    if numbered:
        rest = value[numbered.end() :]
        return rest.endswith("?") or bool(_QUESTION_OPENER.match(rest))
    return value.endswith("?") and len(value) <= 140


def _retitle_exercises(lesson: LessonContent) -> None:
    for step in lesson.steps:
        if _looks_like_exercise(step.title):
            step.title = _concept_title(step.title, step.section_description)
        for substep in step.substeps:
            if _looks_like_exercise(substep.heading):
                substep.heading = _concept_title(substep.heading, substep.description)


def _concept_title(text: str, fallback: str) -> str:
    value = _EXERCISE_NUMBER.sub("", " ".join(text.split())).rstrip("?").strip()
    value = _QUESTION_OPENER.sub("", value).strip(" .:-")
    if len(value) < 3:
        sentence = _QUESTION_OPENER.sub("", fallback.strip().split(".")[0]).strip(" .:-?")
        value = sentence
    if len(value) < 3:
        value = "Teaching idea"
    return value[:80]
