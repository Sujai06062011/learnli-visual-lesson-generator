"""Build a 3×3 lesson from a topic's own extracted paragraphs and equations."""

from __future__ import annotations

import json
import re
from pathlib import Path

from schemas.models import ChapterAnalysis, LessonContent, LessonStep, LessonSubstep, SymbolHelp, TopicOutline
from services.textutil import clip, sentences, squash, usable_equation

_STEP_ROLES = (
    ("Set up the idea", "What the section introduces"),
    ("Follow the principle", "What the section shows happening"),
    ("Use and check", "How the section applies the idea"),
)
_SYMBOLS = (
    ("E°cell", "standard cell potential"),
    ("Ecell", "cell potential"),
    ("E°", "standard electrode potential"),
    ("ΔrG", "standard Gibbs energy change"),
    ("Λm", "molar conductivity"),
    ("Λ", "molar conductivity"),
    ("κ", "conductivity"),
    ("ρ", "resistivity"),
    ("ΔG", "Gibbs energy change"),
    ("n", "number of electrons"),
    ("F", "Faraday constant"),
    ("R", "gas constant"),
    ("T", "temperature"),
    ("Q", "reaction quotient"),
    ("K", "equilibrium constant"),
)


def generate(topic: TopicOutline, analysis: ChapterAnalysis) -> LessonContent:
    pool = _sentence_pool(topic)
    slices = _slices(pool, 9)
    pages = _cite(topic)
    printed = _printed(topic)
    steps: list[LessonStep] = []
    for step_index, (role, description) in enumerate(_STEP_ROLES):
        substeps: list[LessonSubstep] = []
        for offset in range(3):
            slot = step_index * 3 + offset
            text = slices[slot] or _fallback_sentence(topic, slot)
            heading = _heading(text, slot)
            substeps.append(
                LessonSubstep(
                    id=f"{step_index + 1}.{offset + 1}",
                    heading=heading,
                    description=_with_citation(text, printed or pages),
                    teacher_explanation=text,
                    observation=_first_match(topic.observations, slot),
                    principle=_first_match(topic.principles, slot),
                    source_pages=pages,
                    printed_pages=printed,
                )
            )
        steps.append(
            LessonStep(
                title=_step_title(topic.title, role, slices[step_index * 3]),
                section_description=clip(description + " " + (slices[step_index * 3] or topic.title), 220),
                key_point=clip(slices[step_index * 3] or topic.title, 160),
                substeps=substeps,
            )
        )
    equation_lines = []
    seen: set[str] = set()
    for equation in topic.equations:
        if not usable_equation(equation.expression):
            continue
        key = re.sub(r"\s+", "", equation.expression)
        if key in seen:
            continue
        seen.add(key)
        equation_lines.append(equation.expression)
        if len(equation_lines) >= 6:
            break
    equation_text = "\n".join(equation_lines)
    if not equation_text:
        equation_text = "This section does not isolate a single equation in the extracted text."
    lesson = LessonContent(
        topic_id=topic.id,
        title=topic.title,
        learning_objectives=_objectives(topic, analysis),
        steps=steps,
        equation_heading=f"Relations in {topic.title}",
        equation_text=equation_text,
        symbols=_symbols(equation_text, topic),
        real_world=_first_match(topic.applications, 0),
        misconception=_first_match(topic.misconceptions, 0),
        source_pages=pages,
        printed_pages=printed,
        generation_mode="source_structured",
    )
    try:
        from services.openai_client import rewrite_descriptions

        return rewrite_descriptions(lesson, topic.source_paragraphs)
    except Exception:
        lesson.generation_mode = "source_structured"
        return lesson


def _sentence_pool(topic: TopicOutline) -> list[str]:
    pool: list[str] = []
    seen: set[str] = set()
    for paragraph in topic.source_paragraphs:
        parts = sentences(paragraph) or ([squash(paragraph)] if len(squash(paragraph)) > 40 else [])
        for part in parts:
            key = part.lower()
            if key in seen:
                continue
            seen.add(key)
            pool.append(part)
    for equation in topic.equations[:4]:
        line = f"The extracted relation is {equation.expression}."
        if line.lower() not in seen:
            pool.append(line)
    return pool


def _slices(pool: list[str], count: int) -> list[str]:
    if not pool:
        return [""] * count
    slices: list[str] = []
    size = max(1, len(pool) // count)
    for index in range(count):
        start = min(index * size, len(pool) - 1)
        end = len(pool) if index == count - 1 else min(len(pool), start + size)
        chunk = pool[start:end] or [pool[start]]
        slices.append(" ".join(chunk[:3]))
    return slices


def _heading(text: str, slot: int) -> str:
    words = squash(text).split()
    if len(words) < 3:
        return f"Part {slot + 1}"
    heading = " ".join(words[:7]).rstrip(".,;:")
    return clip(heading, 58)


def _step_title(topic: str, role: str, text: str) -> str:
    words = [word for word in squash(text).split() if word[:1].isupper() or len(word) > 5]
    if len(words) >= 3:
        return clip(" ".join(words[:5]), 42)
    short = re.sub(r"^\d+\.\d+\s+", "", topic)
    return clip(f"{role.split()[0]} {short}", 42)


def _with_citation(text: str, pages: list[int]) -> str:
    body = clip(text, 680)
    if not pages:
        return body
    if len(pages) == 1:
        cite = f"p. {pages[0]}"
    else:
        cite = f"pp. {pages[0]}–{pages[-1]}"
    return f"{body} ({cite})"


def _cite(topic: TopicOutline) -> list[int]:
    return topic.printed_pages or topic.pages


def _printed(topic: TopicOutline) -> list[int]:
    return topic.printed_pages


def _fallback_sentence(topic: TopicOutline, slot: int) -> str:
    if topic.source_paragraphs:
        return topic.source_paragraphs[min(slot, len(topic.source_paragraphs) - 1)]
    return f"The extracted section {topic.title} does not contain enough prose for this substep."


def _first_match(values: list[str], slot: int) -> str:
    if not values:
        return ""
    return values[slot % len(values)]


def _objectives(topic: TopicOutline, analysis: ChapterAnalysis) -> list[str]:
    title_words = {word.lower() for word in re.sub(r"^\d+\.\d+\s+", "", topic.title).split() if len(word) > 3}
    matched = [
        objective
        for objective in analysis.objectives
        if title_words and any(word in objective.lower() for word in title_words)
    ]
    if matched:
        return [clip(item, 180) for item in matched[:5]]
    opening = _sentence_pool(topic)[:3]
    return [clip(item, 180) for item in opening] or [f"Follow the account of {topic.title} given in the chapter."]


def _symbols(equation_text: str, topic: TopicOutline) -> list[SymbolHelp]:
    if equation_text.startswith("This section does not"):
        return []
    blob = " ".join(topic.source_paragraphs)
    found: list[SymbolHelp] = []
    for symbol, fallback in _SYMBOLS:
        if symbol not in equation_text:
            continue
        meaning = _meaning_from_source(symbol, blob) or (
            f"The symbol {symbol} appears in an equation extracted from this section. "
            "Its wording in the chapter should be read with the cited pages."
        )
        if fallback and _meaning_from_source(symbol, blob):
            meaning = _meaning_from_source(symbol, blob)
        found.append(
            SymbolHelp(
                symbol=symbol,
                meaning=meaning,
                visual_heading=f"Visual help — {symbol}",
                visual_description=clip(meaning, 180),
            )
        )
        if len(found) >= 8:
            break
    return found


def _meaning_from_source(symbol: str, blob: str) -> str:
    pattern = re.compile(rf"{re.escape(symbol)}.{{0,40}}\bis\b.{{10,140}}", re.I)
    match = pattern.search(blob)
    if not match:
        return ""
    return clip(match.group(0), 180)


def save_lesson(lesson: LessonContent, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lesson.model_dump_json(indent=2), encoding="utf-8")


def load_lesson(path: Path) -> LessonContent:
    return LessonContent.model_validate(json.loads(path.read_text(encoding="utf-8")))
