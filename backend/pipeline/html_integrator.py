"""Fill the supplied LearnLI template without changing its scripts or layout."""

from __future__ import annotations

from pathlib import Path

from config import settings
from schemas.models import ChapterAnalysis, LessonContent, VisualSequences
from services.textutil import js_literal

_LABELS = {
    "notice": "What to Notice",
    "equationKicker": "Explore the equation / relation",
    "symbolHelp": "Basic Symbol Help:",
    "showEquation": "Show equation",
    "backExplanation": "Back to explanation",
    "visualHelp": "Visual Help",
    "backVisual": "Back",
    "workspace": "Visual Workspace",
    "visualHeading": "Symbol Visual Help",
    "visualDescription": "A short visual explanation appears here.",
    "symbolMeaningDefault": "",
    "symbolMeaningFallback": "See the cited pages for this symbol.",
    "previousMain": "Previous main step",
    "nextMain": "Next main step",
    "previousSubstep": "Previous step",
    "nextSubstep": "Next step",
    "resetVisual": "Reset",
    "mainStepAria": "Main step",
    "selectSubstepAria": "Select substep",
    "visualHelpFor": "Visual help for",
    "returnMainVisual": "Back to main visual",
}


def integrate(
    lesson: LessonContent,
    visuals: VisualSequences,
    analysis: ChapterAnalysis,
    destination: Path,
    template_path: Path | None = None,
) -> str:
    template = (template_path or settings.template_path).read_text(encoding="utf-8")
    dictionary = _topic_dictionary(lesson, analysis)
    visual_data = {
        "mainSteps": [[sequence.model_dump() for sequence in group] for group in visuals.mainSteps],
        "symbolVisuals": {key: value.model_dump() for key, value in visuals.symbolVisuals.items()},
    }
    html = _replace_assignment(template, "TOPIC_DICTIONARY", js_literal(dictionary))
    html = _replace_assignment(html, "VISUAL_SEQUENCE_DATA", js_literal(visual_data))
    if "window.TOPIC_DICTIONARY = {" not in html or "window.VISUAL_SEQUENCE_DATA = {" not in html:
        raise RuntimeError("The lesson template lost a required data assignment.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf-8")
    return html


def integrate_biology(
    lesson: LessonContent,
    visuals: VisualSequences,
    analysis: ChapterAnalysis,
    destination: Path,
    template_path: Path | None = None,
) -> str:
    template = (template_path or settings.biology_template_path).read_text(encoding="utf-8")
    pictures = [sequence for group in visuals.mainSteps for sequence in group]
    sections = []
    cursor = 0
    for step in lesson.steps:
        steps = []
        for substep in step.substeps:
            picture = pictures[cursor] if cursor < len(pictures) else None
            cursor += 1
            sentences = [part.strip() for part in substep.description.replace("\n", " ").split(". ") if part.strip()]
            steps.append(
                {
                    "heading": substep.heading,
                    "points": sentences or [substep.description],
                    "svg": picture.html if picture else "",
                    "animations": [item.model_dump() for item in picture.animations] if picture else [],
                }
            )
        sections.append({"title": step.title, "steps": steps})
    number = f"{analysis.chapter_number} " if analysis.chapter_number else ""
    payload = {
        "intro": {
            "title": lesson.title,
            "description": lesson.steps[0].section_description if lesson.steps else lesson.title,
            "curriculum": [
                f"Aligned with Grade {analysis.grade} {analysis.subject}.",
                f"Chapter {number}{analysis.chapter_title}".strip(),
                "The sections follow the teaching text of this topic.",
            ],
            "objectives": lesson.learning_objectives[:8] or [lesson.title],
            "instructions": [
                {"title": f"Step {index} – {section['title']}", "description": "Read the explanation and watch the picture for this section."}
                for index, section in enumerate(sections, start=1)
            ],
        },
        "header": {
            "title": lesson.title,
            "meta": f"Grade {analysis.grade} {analysis.subject} · {analysis.chapter_title}",
        },
        "sections": sections,
    }
    html = _replace_assignment(template, "BIOLOGY_LESSON", js_literal(payload))
    if "window.BIOLOGY_LESSON = {" not in html:
        raise RuntimeError("The biology template lost its lesson data.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf-8")
    return html


def _topic_dictionary(lesson: LessonContent, analysis: ChapterAnalysis) -> dict:
    pages = lesson.printed_pages or lesson.source_pages
    page_text = f"pp. {pages[0]}–{pages[-1]}" if len(pages) > 1 else (f"p. {pages[0]}" if pages else "the chapter")
    number = f"{analysis.chapter_number:02d} " if analysis.chapter_number else ""
    return {
        "start": {
            "title": f"Visual Learning — {lesson.title}",
            "intro": lesson.steps[0].section_description if lesson.steps else lesson.title,
            "curriculumHeading": "Curriculum Alignment",
            "curriculum": [
                f"Grade {analysis.grade} {analysis.subject}",
                f"Chapter {number}{analysis.chapter_title}".strip(),
                f"Section pages: {page_text}",
            ],
            "objectivesHeading": "Learning Objectives",
            "objectivesIntro": "By completing this visual learning experience, you will be able to:",
            "objectives": lesson.learning_objectives[:8] or [lesson.title],
            "instructionsHeading": "How to Use",
            "instructions": [
                {"title": "Step 1 – Start Learning", "description": "Select Start to open the visual lesson."},
                {"title": "Step 2 – Explore Main Step 1", "description": "Read the explanation beside the first visual."},
                {"title": "Step 3 – Move Through Substeps", "description": "Use the visual controls to move through the three parts."},
                {"title": "Step 4 – Explore Main Step 2", "description": "Open the second main step and compare the visual."},
                {"title": "Step 5 – Explore Main Step 3", "description": "Continue with the third main step."},
                {"title": "Step 6 – Explore Equations", "description": "Select Show equation for the relations extracted from the chapter."},
                {"title": "Step 7 – Complete Visual Learning", "description": "Review the key point for each main step."},
            ],
            "button": "Start",
        },
        "header": {
            "eyebrow": f"Grade {analysis.grade} · {analysis.subject} · Visual Learning",
            "title": lesson.title,
        },
        "section": {
            "title": lesson.steps[0].title if lesson.steps else lesson.title,
            "description": lesson.steps[0].section_description if lesson.steps else lesson.title,
        },
        "mainSteps": [
            {
                "title": step.title,
                "sectionDescription": step.section_description,
                "keyPoint": step.key_point,
                "substeps": [
                    {"heading": substep.heading, "description": substep.description}
                    for substep in step.substeps
                ],
            }
            for step in lesson.steps
        ],
        "equation": {
            "heading": lesson.equation_heading,
            "text": lesson.equation_text,
            "symbols": [
                {
                    "symbol": item.symbol,
                    "meaning": item.meaning,
                    "visualHelp": {
                        "heading": item.visual_heading or f"Visual help — {item.symbol}",
                        "description": item.visual_description or item.meaning,
                    },
                }
                for item in lesson.symbols
            ],
        },
        "labels": _LABELS,
    }


def _replace_assignment(html: str, variable: str, literal: str) -> str:
    token = f"window.{variable} ="
    start = html.find(token)
    if start < 0:
        raise RuntimeError(f"The template has no {token} assignment.")
    brace = html.find("{", start)
    end = _matching_brace(html, brace)
    cursor = end + 1
    while cursor < len(html) and html[cursor] in " \t\r\n":
        cursor += 1
    if cursor < len(html) and html[cursor] == ";":
        cursor += 1
    return html[:start] + f"window.{variable} = {literal};" + html[cursor:]


def _matching_brace(html: str, opening: int) -> int:
    depth = 0
    quote = ""
    escaped = False
    line_comment = False
    block_comment = False
    index = opening
    while index < len(html):
        char = html[index]
        nxt = html[index + 1] if index + 1 < len(html) else ""
        if line_comment:
            if char == "\n":
                line_comment = False
            index += 1
            continue
        if block_comment:
            if char == "*" and nxt == "/":
                block_comment = False
                index += 2
                continue
            index += 1
            continue
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            index += 1
            continue
        if char == "/" and nxt == "/":
            line_comment = True
            index += 2
            continue
        if char == "/" and nxt == "*":
            block_comment = True
            index += 2
            continue
        if char in {'"', "'"}:
            quote = char
            index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise RuntimeError("Could not find the end of a template data object.")
