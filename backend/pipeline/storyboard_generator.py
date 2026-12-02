"""Ask OpenAI for the nine-scene storyboard. Python checks that nine scenes came back."""

from __future__ import annotations

import json
from pathlib import Path

from schemas.models import LessonContent, Storyboard, TopicOutline
from services.openai_client import complete

_INSTRUCTIONS = """You are the scientific storyboard artist for one visual lesson.

Write one scene for every substep, in the same order as the lesson. Do not add or drop a scene. Each scene must say what the student sees at the start, what changes, and what the final frame holds.

Describe real objects from the lesson: vessels, electrodes, meters, ions, arrows, labels, and measurements. Give positions in words a drawing model can follow, such as "left beaker" or "meter above the wire".

The animation field must describe the motion, not a static caption. The accuracy checklist must say what would make the picture scientifically wrong.

Use only the supplied lesson and topic extract. Do not invent a voltage, a colour change, or a product the extract does not support.

Fill the visual object as a short machine-readable summary of the same scene. Python will not replace your scene with its own sequence."""


def generate(topic: TopicOutline, lesson: LessonContent) -> Storyboard:
    payload = json.dumps({"topic": topic.model_dump(), "lesson": lesson.model_dump()}, ensure_ascii=True)[:80000]
    story = complete("storyboard", Storyboard, _INSTRUCTIONS, payload, topic=topic.title)
    story.topic_id = topic.id
    story.title = topic.title
    errors = _shape_errors(story, lesson)
    if errors:
        story = complete(
            "storyboard-correction",
            Storyboard,
            _INSTRUCTIONS,
            payload + "\n\nThe previous storyboard was rejected:\n- " + "\n- ".join(errors),
            topic=topic.title,
        )
        story.topic_id = topic.id
        story.title = topic.title
        errors = _shape_errors(story, lesson)
    if errors:
        raise RuntimeError(f"OpenAI storyboard for {topic.title} is still invalid: {'; '.join(errors)}")
    return story


def save_storyboard(storyboard: Storyboard, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(storyboard.model_dump_json(indent=2), encoding="utf-8")


def load_storyboard(path: Path) -> Storyboard:
    return Storyboard.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _shape_errors(story: Storyboard, lesson: LessonContent) -> list[str]:
    expected = [substep.id for step in lesson.steps for substep in step.substeps]
    found = [slot.substep_id for slot in story.slots]
    errors: list[str] = []
    if found != expected:
        errors.append(f"scenes must be {expected}, received {found}")
    for slot in story.slots:
        if len(slot.animation.strip()) < 12:
            errors.append(f"{slot.substep_id} has no animation description")
        if not slot.objects:
            errors.append(f"{slot.substep_id} lists no objects")
    return errors
