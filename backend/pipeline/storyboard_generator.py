"""Ask OpenAI for the nine-scene storyboard. Python checks that nine scenes came back."""

from __future__ import annotations

import json
from pathlib import Path

from schemas.models import LessonContent, Storyboard, TopicOutline
from services.openai_client import complete

_INSTRUCTIONS = """You are the scientific storyboard artist for one visual lesson.

Write one scene for every substep, in the same order as the lesson. Do not add or drop a scene. Each of the nine scenes must show a different moment or a different part of the apparatus. Do not repeat one generic cell, beaker, or circuit for every substep.

Name the objects the source actually describes. A dry cell, a lead storage battery, a fuel cell, and a Daniell cell are different objects. Do not draw one of them as a substitute for another.

Each scene must say what the student sees at the start, what moves or changes, and what the final frame holds. The animation field must describe that movement, including what travels and in which direction. A fade with nothing moving is not enough.

The accuracy checklist must name the wrong components that would make this picture scientifically false.

Use only the supplied lesson and topic extract. Do not invent a voltage, a colour change, or a product the extract does not support. Do not turn an exercise question into a scene.

Fill visual.family with a short unique scene name for this substep. Python does not draw from that name."""

_FLEXIBLE = """You are the scientific storyboard artist for one visual lesson.

Write one scene for every substep, in the same order as the lesson. Do not add or drop a scene. The number of scenes is the number of substeps. Each scene must show a different moment. Do not repeat one drawing for substeps that teach different ideas.

Name the objects the source actually describes. Each scene must say what the student sees at the start, what moves or changes, and what the final frame holds. The animation field must describe that movement. A fade with nothing moving is not enough.

The accuracy checklist must name the wrong components that would make this picture scientifically false.

Use only the supplied lesson and topic extract. Do not invent a measurement, a colour change, or a product the extract does not support.

Fill visual.family with a short unique scene name for this substep. Python does not draw from that name."""


def generate(topic: TopicOutline, lesson: LessonContent, guidance: str = "", *, strict: bool = True) -> Storyboard:
    payload = json.dumps({"topic": topic.model_dump(), "lesson": lesson.model_dump()}, ensure_ascii=True)[:80000]
    if guidance.strip():
        payload = guidance.strip() + "\n\n" + payload
    instructions = _INSTRUCTIONS if strict else _FLEXIBLE
    story = complete("storyboard", Storyboard, instructions, payload, topic=topic.title)
    story.topic_id = topic.id
    story.title = topic.title
    errors = _shape_errors(story, lesson)
    if errors:
        story = complete(
            "storyboard-correction",
            Storyboard,
            instructions,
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
    seen_animation: set[str] = set()
    seen_objects: set[str] = set()
    for slot in story.slots:
        if len(slot.animation.strip()) < 12:
            errors.append(f"{slot.substep_id} has no animation description")
        if not slot.objects:
            errors.append(f"{slot.substep_id} lists no objects")
        animation_key = " ".join(slot.animation.lower().split())
        object_key = "|".join(sorted(item.name.lower() for item in slot.objects))
        if animation_key in seen_animation and object_key in seen_objects:
            errors.append(f"{slot.substep_id} repeats an earlier scene")
        seen_animation.add(animation_key)
        seen_objects.add(object_key)
    return errors
