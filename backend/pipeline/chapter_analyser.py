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

The user message is text extracted from the chapter PDF, with page numbers. Decide the chapter title, the sections, and every major visual-learning topic from that extract.

A topic may be a numbered section, or a classroom experiment or comparison that the extract supports even when it is not its own heading. Include the pages the topic uses.

For each topic, copy short excerpts into source_paragraphs from the extract. Do not invent equations, numerical results, observations, or experiments that the extract does not support. Put those equations in the equations list using the extracted wording.

Return every field of the schema. Use 0 for chapter_number or printed_page when the extract does not give one."""


def analyse(extracted: dict, grade: str, subject: str, output_path: Path | None = None) -> ChapterAnalysis:
    packet = _source_packet(extracted)
    result = complete("chapter-analysis", ChapterAI, _INSTRUCTIONS, packet)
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
        "",
    ]
    for page in extracted.get("pages") or []:
        lines.append(f"## PDF page {page.get('page_number')} (printed {page.get('printed_page') or 'unknown'})")
        for heading in page.get("headings") or []:
            lines.append(f"Heading: {heading.get('text')}")
        for equation in page.get("equations") or []:
            lines.append(f"Equation: {equation.get('expression')}")
        for caption in page.get("figure_captions") or []:
            lines.append(f"Caption: {caption}")
        text = (page.get("text") or "").strip()
        if len(text) > 1800:
            text = text[:1800] + "…"
        if text:
            lines.append(text)
        lines.append("")
    packet = "\n".join(lines)
    return packet[:120000]
