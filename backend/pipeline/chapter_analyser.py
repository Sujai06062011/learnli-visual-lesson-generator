"""Ask OpenAI for the chapter analysis. Python only packages the extract."""

from __future__ import annotations

import json
from pathlib import Path

from config import settings
from schemas.models import ChapterAnalysis, EquationItem, TopicOutline
from schemas.openai_models import ChapterAI
from services.openai_client import complete
from services.textutil import slug, squash

_INSTRUCTIONS = """You are analysing one CBSE Grade 11 or 12 Physics or Chemistry chapter for a visual lesson.

The user message is text extracted from the chapter PDF. Each section is already split into teaching text, worked examples, and exercise questions.

Decide the chapter title and one topic for each numbered teaching section, in the order the sections appear. A topic keeps that section's scope. Do not merge it with the next section, and do not start it with the previous section's questions.

Copy source_paragraphs only from Teaching text. Worked examples may be noted as examples. Lines under Exercise questions are not teaching content: do not copy them into source_paragraphs, definitions, or the topic title.

Do not invent equations, numerical results, observations, or experiments. Put equations from the teaching text into the equations list using the extracted wording.

Return every field of the schema. Use 0 for chapter_number or printed_page when the extract does not give one."""


def analyse(extracted: dict, grade: str, subject: str, output_path: Path | None = None) -> ChapterAnalysis:
    packet = _source_packet(extracted)
    instructions = _INSTRUCTIONS
    if subject == "Biology":
        instructions = _INSTRUCTIONS.replace("Physics or Chemistry chapter", "Biology chapter")
    result = complete("chapter-analysis", ChapterAI, instructions, packet)
    topics = _topics(result)
    omitted: list[str] = []
    if len(topics) > settings.max_topics:
        omitted = [topic.title for topic in topics[settings.max_topics :]]
        topics = topics[: settings.max_topics]
    warnings = list(result.warnings)
    if omitted:
        warnings.append(
            f"Stopped after {settings.max_topics} topics. Remaining titles were not generated: {', '.join(omitted)}."
        )
    analysis = ChapterAnalysis(
        chapter_title=squash(result.chapter_title) or squash(extracted.get("chapter_title") or "") or "Chapter",
        chapter_number=result.chapter_number or extracted.get("chapter_number"),
        grade=str(grade),
        subject=subject,
        objectives=result.objectives,
        sections=result.sections or [topic.title for topic in topics],
        topics=topics,
        warnings=warnings,
        generation_mode="openai",
        omitted_headings=omitted,
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    return analysis


def load_analysis(path: Path) -> ChapterAnalysis:
    return ChapterAnalysis.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _topics(result: ChapterAI) -> list[TopicOutline]:
    topics: list[TopicOutline] = []
    used: set[str] = set()
    for index, item in enumerate(result.topics):
        title = squash(item.title)
        if not title:
            continue
        topic_id = slug(title)
        if topic_id in used:
            topic_id = f"{topic_id}-{index + 1}"
        used.add(topic_id)
        topics.append(
            TopicOutline(
                id=topic_id,
                title=title,
                subtopics=item.subtopics,
                pages=item.pages,
                printed_pages=[page for page in item.printed_pages if page],
                suitable_for_animation=item.suitable_for_animation,
                animation_reason=item.animation_reason,
                requires_interactive_3d=item.requires_interactive_3d,
                key_concepts=item.key_concepts,
                principles=item.principles,
                definitions=item.definitions,
                equations=[
                    EquationItem(
                        expression=equation.expression,
                        page=equation.page,
                        printed_page=equation.printed_page or None,
                        context=equation.context,
                    )
                    for equation in item.equations
                    if equation.expression.strip()
                ],
                units=item.units,
                experiments=item.experiments,
                observations=item.observations,
                diagrams=item.diagrams,
                applications=item.applications,
                misconceptions=item.misconceptions,
                prerequisites=item.prerequisites,
                source_paragraphs=item.source_paragraphs,
                figure_captions=item.figure_captions,
            )
        )
    if not topics:
        raise RuntimeError("OpenAI chapter analysis did not return any topics.")
    return topics


def _source_packet(extracted: dict) -> str:
    lines = [
        f"Detected title: {extracted.get('chapter_title') or ''}",
        f"Detected chapter number: {extracted.get('chapter_number') or ''}",
        "Teaching text is the only source for topics and lessons. Exercise questions are listed so you can see the boundary. Do not teach them.",
        "",
    ]
    section = {"title": "Opening", "page": None, "concept": [], "examples": [], "exercises": []}
    sections = [section]
    for page in extracted.get("pages") or []:
        page_label = f"PDF page {page.get('page_number')} (printed {page.get('printed_page') or 'unknown'})"
        blocks = page.get("blocks")
        if not blocks:
            text = (page.get("text") or "").strip()
            if text:
                section["concept"].append(f"[{page_label}] {text[:4000]}")
            continue
        for block in blocks:
            role = block.get("role") or "concept"
            text = squash(block.get("text") or "")
            if not text or block.get("kind") == "marker":
                continue
            if role == "heading":
                section = {"title": text, "page": page_label, "concept": [], "examples": [], "exercises": []}
                sections.append(section)
                continue
            bucket = "exercises" if role == "exercise" else "examples" if role == "example" else "concept"
            section[bucket].append(f"[{page_label}] {text}")
        for equation in page.get("equations") or []:
            if equation.get("role") not in (None, "concept"):
                continue
            section["concept"].append(f"[{page_label}] Equation: {equation.get('expression')}")
    for item in sections:
        if not item["concept"] and not item["examples"] and not item["exercises"]:
            continue
        lines.append(f"## Section: {item['title']}")
        if item["concept"]:
            lines.append("Teaching text:")
            lines.extend(item["concept"][:12])
        if item["examples"]:
            lines.append("Worked examples (illustrations, not the lesson introduction):")
            lines.extend(item["examples"][:4])
        if item["exercises"]:
            lines.append("Exercise questions (do not use as a heading, introduction, or explanation):")
            lines.extend(item["exercises"][:6])
        lines.append("")
    return "\n".join(lines)[:120000]
