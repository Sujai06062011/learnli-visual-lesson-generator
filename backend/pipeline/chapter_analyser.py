"""Turn extracted pages into a chapter analysis grounded in those pages."""

from __future__ import annotations

import json
import re
from pathlib import Path

from schemas.models import ChapterAnalysis, EquationItem, TopicOutline
from services.textutil import sentences, slug, squash

_NUMBERED = re.compile(r"^\d+\.\d+\b")
_PROCESS_WORDS = (
    "cell",
    "electrode",
    "electron",
    "ion",
    "wave",
    "field",
    "ray",
    "current",
    "reaction",
    "force",
    "motion",
    "energy",
    "potential",
    "equilibrium",
    "bond",
    "orbit",
)


def analyse(extracted: dict, grade: str, subject: str, output_path: Path | None = None) -> ChapterAnalysis:
    pages = extracted["pages"]
    chapter_title = squash(extracted.get("chapter_title") or "") or "Chapter"
    headings = _headings(pages, chapter_title)
    numbered = [item for item in headings if _NUMBERED.match(item["title"])]
    chosen = numbered or headings
    if not chosen and pages:
        chosen = [
            {
                "title": chapter_title,
                "page": pages[0]["page_number"],
                "printed": pages[0].get("printed_page"),
            }
        ]
    topics: list[TopicOutline] = []
    used: set[str] = set()
    for index, heading in enumerate(chosen):
        start = heading["page"]
        end = chosen[index + 1]["page"] - 1 if index + 1 < len(chosen) else pages[-1]["page_number"]
        if end < start:
            end = start
        topic_pages = [page for page in pages if start <= page["page_number"] <= end]
        title = heading["title"]
        topic_id = slug(title)
        if topic_id in used:
            topic_id = f"{topic_id}-{index + 1}"
        used.add(topic_id)
        topics.append(_topic_from_pages(topic_id, title, topic_pages))
    objectives = _objectives(pages)
    analysis = ChapterAnalysis(
        chapter_title=chapter_title,
        chapter_number=extracted.get("chapter_number"),
        grade=str(grade),
        subject=subject,
        objectives=objectives,
        sections=[topic.title for topic in topics],
        topics=topics,
        warnings=[item.get("message", "") for item in extracted.get("warnings", []) if item.get("message")],
        generation_mode="source_structured",
    )
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    return analysis


def _headings(pages: list[dict], chapter_title: str) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for page in pages:
        for heading in page.get("headings") or []:
            title = squash(heading.get("text") or "")
            key = title.lower()
            if not title or key in seen or key == chapter_title.lower():
                continue
            if key in {"electrochemistry", "summary", "exercises"}:
                continue
            seen.add(key)
            found.append(
                {
                    "title": title,
                    "page": page["page_number"],
                    "printed": page.get("printed_page"),
                }
            )
    return found


def _topic_from_pages(topic_id: str, title: str, pages: list[dict]) -> TopicOutline:
    paragraphs: list[str] = []
    equations: list[EquationItem] = []
    captions: list[str] = []
    diagrams: list[str] = []
    experiments: list[str] = []
    observations: list[str] = []
    applications: list[str] = []
    misconceptions: list[str] = []
    principles: list[str] = []
    definitions: list[str] = []
    units: list[str] = []
    page_numbers: list[int] = []
    printed: list[int] = []
    for page in pages:
        page_numbers.append(page["page_number"])
        if page.get("printed_page"):
            printed.append(page["printed_page"])
        for paragraph in [part for part in (page.get("text") or "").split("\n\n") if part.strip()]:
            paragraphs.append(squash(paragraph))
            lowered = paragraph.lower()
            if any(word in lowered for word in ("experiment", "apparatus", "procedure", "we take")):
                experiments.append(squash(paragraph)[:400])
            if any(word in lowered for word in ("observe", "observation", "we find", "it is seen")):
                observations.append(squash(paragraph)[:400])
            if any(word in lowered for word in ("used in", "application", "everyday", "device", "battery", "cell phone")):
                applications.append(squash(paragraph)[:400])
            if any(word in lowered for word in ("do not confuse", "misconception", "not to be confused", "it is wrong")):
                misconceptions.append(squash(paragraph)[:400])
            if lowered.startswith(("it is ", "this is ", "a ", "an ")) and " is " in lowered and len(paragraph) < 280:
                definitions.append(squash(paragraph)[:300])
        for equation in page.get("equations") or []:
            expression = squash(equation.get("expression") or "")
            if expression:
                equations.append(
                    EquationItem(
                        expression=expression,
                        page=page["page_number"],
                        printed_page=page.get("printed_page"),
                        context=squash(equation.get("context") or "")[:240],
                    )
                )
        captions.extend(page.get("figure_captions") or [])
        for image in page.get("image_references") or []:
            diagrams.append(f"Figure image on PDF page {page['page_number']} ({image.get('file')})")
        for table in page.get("tables") or []:
            diagrams.append(f"Table on PDF page {page['page_number']} with {len(table.get('rows') or [])} rows")
        for label in page.get("diagram_labels") or []:
            if label not in diagrams:
                diagrams.append(f"Diagram label: {label}")
    blob = " ".join(paragraphs).lower()
    for symbol, unit in (
        ("s m", "S m⁻¹"),
        ("volt", "V"),
        ("ohm", "Ω"),
        ("coulomb", "C"),
        ("mol", "mol"),
        ("kelvin", "K"),
    ):
        if symbol in blob:
            units.append(unit)
    suitable = any(word in blob for word in _PROCESS_WORDS) or bool(equations) or bool(captions)
    requires_3d = any(phrase in blob for phrase in ("three-dimensional", "3d model", "stereoscopic"))
    concepts = _concepts(title, paragraphs)
    return TopicOutline(
        id=topic_id,
        title=title,
        subtopics=_subtopics(paragraphs),
        pages=page_numbers,
        printed_pages=sorted(set(printed)),
        suitable_for_animation=suitable,
        animation_reason=(
            "The section describes a process, relation, or figure that can be shown as a sequence."
            if suitable
            else "The section is mostly prose; the lesson uses a labeled concept sequence."
        ),
        requires_interactive_3d=requires_3d,
        key_concepts=concepts,
        principles=principles[:6] or _principles(paragraphs),
        definitions=definitions[:6],
        equations=_unique_equations(equations)[:12],
        units=sorted(set(units)),
        experiments=experiments[:4],
        observations=observations[:4],
        diagrams=diagrams[:12],
        applications=applications[:4],
        misconceptions=misconceptions[:3],
        prerequisites=[],
        source_paragraphs=paragraphs,
        figure_captions=captions[:8],
    )


def _concepts(title: str, paragraphs: list[str]) -> list[str]:
    concepts = [title]
    for paragraph in paragraphs[:8]:
        for sentence in sentences(paragraph)[:1]:
            if sentence not in concepts:
                concepts.append(sentence[:140])
            if len(concepts) >= 6:
                return concepts
    return concepts


def _principles(paragraphs: list[str]) -> list[str]:
    found: list[str] = []
    for paragraph in paragraphs:
        lowered = paragraph.lower()
        if any(word in lowered for word in ("therefore", "thus", "hence", "law", "principle", "equal")):
            found.append(squash(paragraph)[:280])
        if len(found) >= 4:
            break
    return found


def _subtopics(paragraphs: list[str]) -> list[str]:
    subtopics: list[str] = []
    for paragraph in paragraphs:
        match = re.match(r"^(\d+\.\d+\.\d+)\s+(.{8,80})", paragraph)
        if match:
            subtopics.append(squash(match.group(0))[:80])
    return subtopics[:8]


def _unique_equations(equations: list[EquationItem]) -> list[EquationItem]:
    unique: list[EquationItem] = []
    seen: set[str] = set()
    for equation in equations:
        key = re.sub(r"\s+", "", equation.expression.lower())
        if key in seen or len(key) < 3:
            continue
        seen.add(key)
        unique.append(equation)
    return unique


def _objectives(pages: list[dict]) -> list[str]:
    if not pages:
        return []
    text = pages[0].get("text") or ""
    found = [sentence for sentence in sentences(text) if 30 < len(sentence) < 180]
    return found[:8]


def load_analysis(path: Path) -> ChapterAnalysis:
    return ChapterAnalysis.model_validate(json.loads(path.read_text(encoding="utf-8")))
