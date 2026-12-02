"""Optional OpenAI rewrite. Equations always stay on the extracted text."""

from __future__ import annotations

import json
from pathlib import Path

from config import settings
from schemas.models import LessonContent

_PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "lesson_design.md"


def rewrite_descriptions(lesson: LessonContent, source_paragraphs: list[str]) -> LessonContent:
    if not settings.model_calls_enabled:
        return lesson
    from openai import OpenAI

    client = OpenAI(api_key=settings.openai_api_key, timeout=settings.openai_timeout_seconds, max_retries=2)
    system = _PROMPT.read_text(encoding="utf-8") if _PROMPT.exists() else "Rewrite lesson descriptions using only the source."
    payload = {
        "topic": lesson.title,
        "source": "\n\n".join(source_paragraphs)[:12000],
        "substeps": [
            {"id": substep.id, "heading": substep.heading, "description": substep.teacher_explanation}
            for step in lesson.steps
            for substep in step.substeps
        ],
    }
    completion = client.chat.completions.create(
        model=settings.openai_model,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": (
                    "Return JSON {\"substeps\":[{\"id\":\"1.1\",\"heading\":\"\",\"description\":\"\"}]}. "
                    "Use only the source. Do not add equations that are not in the source. "
                    "Keep nine substeps and the same ids.\n"
                    + json.dumps(payload)
                ),
            },
        ],
    )
    content = completion.choices[0].message.content or "{}"
    data = json.loads(content)
    by_id = {item.get("id"): item for item in data.get("substeps") or []}
    for step in lesson.steps:
        for substep in step.substeps:
            updated = by_id.get(substep.id) or {}
            description = (updated.get("description") or "").strip()
            heading = (updated.get("heading") or "").strip()
            if len(description) >= 40:
                substep.teacher_explanation = description
                citation = ""
                if "(" in substep.description and substep.description.rstrip().endswith(")"):
                    citation = " " + substep.description[substep.description.rfind("(") :]
                substep.description = description + citation
            if 3 <= len(heading) <= 70:
                substep.heading = heading
    lesson.generation_mode = "openai"
    return lesson
