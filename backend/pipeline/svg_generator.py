"""Ask OpenAI for each SVG. Python validates the markup and does not draw a replacement.

The nine pictures are separate calls, sent together. Waiting for one before starting the next
made one topic take as long as nine ChatGPT turns.
"""

from __future__ import annotations

import contextvars
import json
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from config import settings
from schemas.models import LessonContent, SequenceAnimation, StorySlot, SymbolHelp, SymbolVisual, VisualSequence, VisualSequences, Storyboard
from schemas.openai_models import SvgPicture, SymbolSvgSet
from services.openai_client import complete

_INSTRUCTIONS = """You draw one original scientific SVG for a single substep of a CBSE visual lesson.

Return the svg string and a motions list. The picture must match this storyboard scene and only the science in that scene. If the user message includes validation_errors and rejected_svg, return a new SVG that fixes every listed error. Do not repeat the rejected markup.

Canvas:
- The root element must be exactly width="680" height="420" viewBox="0 0 680 420".
- No full-canvas border. No script, foreignObject, or event-handler attributes.
- Draw a polished 3D-style scientific illustration with SVG gradients, perspective, depth, lighting, and layered objects.
- Keep labels inside the canvas, apart from each other, and large enough to read.
- Do not copy a textbook figure. Draw an original illustration.
- Do not embed a GIF, PNG, JPEG, or any <image>. The visual must be SVG markup the lesson player can animate.

Motion:
- motions is required. At least one motion must move an object, using transform with a translate, or cx, cy, x, or y. A fade alone is not enough when the storyboard describes travel, flow, or a changing level.
- Include a separate motion for every part that should move, including particles.
- target_id is the element id, without a hash. Give every moving part a unique id.
- start_value and end_value are the from and to values, such as "translate(0px, 0px)" and "translate(90px, 0px)".
- Draw this substep only. Do not reuse the layout of another substep, and do not substitute a generic zinc-copper cell for a different device named in the storyboard.
- The lesson player plays, resets, and loops the motions list with the Web Animations API. Do not use CSS @keyframes, SMIL <animate>, a GIF, or a static picture in place of that motion."""


def generate(
    storyboard: Storyboard,
    symbols: list[SymbolHelp],
    on_progress: Callable[[int, int, str, str], None] | None = None,
    frame_dir: Path | None = None,
    lesson: LessonContent | None = None,
    groups: list[int] | None = None,
) -> VisualSequences:
    substeps = {
        substep.id: substep
        for step in (lesson.steps if lesson else [])
        for substep in step.substeps
    }
    jobs = [(slot, _brief(slot, substeps.get(slot.substep_id))) for slot in storyboard.slots]
    total = len(jobs)
    sequences: list[VisualSequence | None] = [None] * total
    svgs: list[str] = [""] * total
    notes: list[str] = []
    finished = 0
    progress_lock = threading.Lock()

    def draw(index: int) -> tuple[int, VisualSequence, str, list[str]]:
        slot, context = jobs[index]
        cached = _cached_picture(frame_dir, slot.substep_id)
        if cached is not None:
            return index, cached[0], cached[1], []
        sequence, svg, found = _render(storyboard, slot, context, [])
        _store_picture(frame_dir, slot.substep_id, sequence, svg)
        return index, sequence, svg, found

    def submit(pool: ThreadPoolExecutor, fn, *args):
        # A context can be entered by only one thread, so each call gets its own copy.
        return pool.submit(contextvars.copy_context().run, fn, *args)

    workers = min(total, settings.svg_concurrency) if total else 1
    with ThreadPoolExecutor(max_workers=workers + 1) as pool:
        symbol_future = submit(pool, _symbols, storyboard, symbols)
        pending = [submit(pool, draw, index) for index in range(total)]
        failures: list[Exception] = []
        for future in as_completed(pending):
            try:
                index, sequence, svg, found = future.result()
            except Exception as exc:
                failures.append(exc)
                continue
            sequences[index] = sequence
            svgs[index] = svg
            notes.extend(found)
            with progress_lock:
                finished += 1
                done = finished
            if on_progress:
                slot = jobs[index][0]
                on_progress(done, total, slot.substep_id, slot.scene_title)
        if failures:
            raise failures[0]
        symbol_visuals = symbol_future.result()

    seen: list[str] = []
    ordered: list[VisualSequence] = []
    for index, (slot, context) in enumerate(jobs):
        sequence = sequences[index]
        svg = svgs[index]
        if sequence is None:
            raise RuntimeError(f"OpenAI SVG for {storyboard.title} {slot.substep_id} was not returned.")
        layout = _layout(svg)
        if layout in seen:
            sequence, svg, found = _render(
                storyboard,
                slot,
                {**context, "rejected_svg": svg, "validation_errors": ["this picture repeats another substep's layout"]},
                seen,
            )
            notes.extend(found)
        seen.append(_layout(svg))
        if frame_dir:
            destination = frame_dir / f"{slot.substep_id}.svg"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(svg, encoding="utf-8")
        ordered.append(sequence)
    if groups:
        main_steps: list[list[VisualSequence]] = []
        cursor = 0
        for count in groups:
            main_steps.append(ordered[cursor : cursor + count])
            cursor += count
    else:
        main_steps = [ordered[0:3], ordered[3:6], ordered[6:9]]
    return VisualSequences(
        topic_id=storyboard.topic_id,
        mainSteps=main_steps,
        symbolVisuals=symbol_visuals,
        requires_interactive_3d=any(slot.visual.requires_interactive_3d for slot in storyboard.slots),
        notes=notes,
    )


def _brief(slot: StorySlot, substep) -> dict:
    return {
        "substep_id": slot.substep_id,
        "scene_title": slot.scene_title,
        "lesson_heading": substep.heading if substep else slot.scene_title,
        "lesson_explanation": substep.description if substep else "",
        "what_to_draw": slot.scientific_explanation,
        "objects": [item.name for item in slot.objects],
        "motion": slot.animation,
        "starts_as": slot.initial_state,
        "ends_as": slot.final_state,
        "labels": slot.labels,
        "equation": slot.equation,
    }


def _render(storyboard: Storyboard, slot: StorySlot, context: dict, seen_layouts: list[str]) -> tuple[VisualSequence, str, list[str]]:
    stage = "svg-correction" if context.get("validation_errors") else "svg"
    picture = _picture(storyboard, slot.substep_id, context, stage)
    sequence_id = f"visual-{slot.substep_id.replace('.', '-')}"
    svg = _normalise_svg(picture.svg)
    motions = _animations(picture.motions)
    errors = _problems(sequence_id, svg, motions, seen_layouts)
    attempts = 0
    while errors and attempts < settings.max_review_attempts:
        attempts += 1
        picture = _picture(
            storyboard,
            slot.substep_id,
            {**context, "rejected_svg": svg, "validation_errors": errors},
            "svg-correction",
        )
        svg = _normalise_svg(picture.svg)
        motions = _animations(picture.motions)
        errors = _problems(sequence_id, svg, motions, seen_layouts)
    note = f"{slot.substep_id} kept with checks still open: {'; '.join(errors)}" if errors else ""
    return (
        VisualSequence(id=sequence_id, visualZoom=1, html=svg, css="", variables={}, animations=motions),
        svg,
        [note] if note else [],
    )


def _cached_picture(frame_dir: Path | None, substep_id: str) -> tuple[VisualSequence, str] | None:
    if frame_dir is None:
        return None
    path = frame_dir / f"{substep_id}.json"
    svg_path = frame_dir / f"{substep_id}.svg"
    if not path.exists() or not svg_path.exists():
        return None
    try:
        sequence = VisualSequence.model_validate(json.loads(path.read_text(encoding="utf-8")))
        svg = svg_path.read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError, ValueError):
        return None
    if not svg.strip():
        return None
    return sequence, svg


def _store_picture(frame_dir: Path | None, substep_id: str, sequence: VisualSequence, svg: str) -> None:
    if frame_dir is None or not svg.strip():
        return
    frame_dir.mkdir(parents=True, exist_ok=True)
    (frame_dir / f"{substep_id}.svg").write_text(svg, encoding="utf-8")
    (frame_dir / f"{substep_id}.json").write_text(sequence.model_dump_json(), encoding="utf-8")


def save_visuals(visuals: VisualSequences, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(visuals.model_dump_json(indent=2), encoding="utf-8")


def load_visuals(path: Path) -> VisualSequences:
    return VisualSequences.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _picture(storyboard: Storyboard, substep_id: str, payload: dict, stage: str) -> SvgPicture:
    return complete(
        stage,
        SvgPicture,
        _INSTRUCTIONS,
        json.dumps(payload, ensure_ascii=True)[:60000],
        topic=storyboard.title,
        substep=substep_id,
        timeout=max(settings.openai_timeout_seconds, 180),
    )


def _symbols(storyboard: Storyboard, symbols: list[SymbolHelp]) -> dict[str, SymbolVisual]:
    if not symbols:
        return {}
    payload = json.dumps(
        {
            "topic": storyboard.title,
            "symbols": [item.model_dump() for item in symbols[:6]],
            "instruction": "One small original animated SVG per symbol, viewBox 0 0 440 270. No GIF, PNG, JPEG, or image embed. At least one motion.",
        }
    )
    result = complete(
        "svg-symbols",
        SymbolSvgSet,
        "Draw a small original animated symbol diagram for each requested symbol. viewBox 0 0 440 270. Use SVG shapes and a motions list. No script, GIF, or embedded image.",
        payload,
        topic=storyboard.title,
        timeout=max(settings.openai_timeout_seconds, 180),
    )
    visuals: dict[str, SymbolVisual] = {}
    for item in result.symbols:
        if not item.symbol or "<svg" not in item.svg.lower():
            continue
        if "<script" in item.svg.lower():
            continue
        visuals[item.symbol] = SymbolVisual(visualZoom=1, html=item.svg, animations=_animations(item.motions))
    return visuals


def _normalise_svg(svg: str) -> str:
    text = svg.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text[: text.rfind("```")]
    return text.strip()


def _animations(motions) -> list[SequenceAnimation]:
    animations: list[SequenceAnimation] = []
    for motion in motions:
        target = motion.target_id.strip()
        if not target:
            continue
        if not target.startswith("#"):
            target = f"#{target}"
        animations.append(
            SequenceAnimation(
                target=target,
                keyframes=[{motion.property_name: motion.start_value}, {motion.property_name: motion.end_value}],
                duration=max(200, int(motion.duration_ms or 1400)),
                delay=max(0, int(motion.delay_ms or 0)),
            )
        )
    return animations


def _layout(svg: str) -> str:
    text = re.sub(r"<text\b[^>]*>.*?</text>", "<text/>", svg, flags=re.I | re.S)
    text = re.sub(r'\s(?:id|transform|opacity)="[^"]*"', "", text)
    text = re.sub(r">[^<]+<", "><", text)
    return re.sub(r"\s+", " ", text)


def _moves(animations: list[SequenceAnimation]) -> bool:
    for animation in animations:
        for frame in animation.keyframes:
            for key, value in frame.items():
                if key in {"transform", "cx", "cy", "x", "y", "x1", "x2", "y1", "y2", "d"}:
                    return True
                if "translate" in str(value):
                    return True
    return False


def _problems(sequence_id: str, svg: str, animations: list[SequenceAnimation], seen_layouts: list[str] | None = None) -> list[str]:
    from pipeline.quality_checker import _SOFT_SVG_CHECKS, _check_svg

    lowered = svg.lower()

    problems = [
        item.detail or item.name
        for item in _check_svg(sequence_id, svg)
        if not item.passed and not any(item.name.endswith(name) for name in _SOFT_SVG_CHECKS)
    ]
    if "<svg" not in lowered:
        problems.append("response is not an SVG")
    if 'width="680"' not in svg and "width='680'" not in svg:
        problems.append("width must be 680")
    if 'height="420"' not in svg and "height='420'" not in svg:
        problems.append("height must be 420")
    if 'viewBox="0 0 680 420"' not in svg and "viewBox='0 0 680 420'" not in svg:
        problems.append("viewBox must be 0 0 680 420")
    if "<image" in lowered or ".gif" in lowered or "data:image" in lowered:
        problems.append("the visual must be drawn as SVG, not a GIF or embedded image")
    if "<animate" in lowered or "@keyframes" in lowered:
        problems.append("motion must be in the motions list so the lesson player can run it")
    if not animations:
        problems.append("the picture has no motion")
    elif not _moves(animations):
        problems.append("the picture only fades; an object must move")
    if seen_layouts and _layout(svg) in seen_layouts:
        problems.append("this picture repeats another substep's layout")
    missing = [item.target for item in animations if item.target.startswith("#") and item.target[1:] not in svg]
    if missing:
        problems.append("motion targets missing from the SVG: " + ", ".join(missing))
    return problems
