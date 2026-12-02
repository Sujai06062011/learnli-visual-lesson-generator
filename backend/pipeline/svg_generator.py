"""Ask OpenAI for each SVG. Python validates the markup and does not draw a replacement."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from config import settings
from schemas.models import SequenceAnimation, SymbolHelp, SymbolVisual, VisualSequence, VisualSequences, Storyboard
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
- motions is required. Include a separate motion for every part that should move, including particle drifts and fades.
- target_id is the element id, without a hash. Give every moving part a unique id.
- property_name is a CSS/SVG property the browser can animate, such as opacity or transform.
- start_value and end_value are the from and to values, such as "0.2" and "1", or "translate(0px, 0px)" and "translate(70px, 0px)".
- The motions must show the change the storyboard describes: ions or electrons travelling, a needle moving, a level changing, or a transition from the initial state to the final state.
- The lesson player plays, resets, and loops the motions list with the Web Animations API. Do not use CSS @keyframes, SMIL <animate>, a GIF, or a static picture in place of that motion."""


def generate(
    storyboard: Storyboard,
    symbols: list[SymbolHelp],
    on_progress: Callable[[int, int, str, str], None] | None = None,
    frame_dir: Path | None = None,
) -> VisualSequences:
    sequences: list[VisualSequence] = []
    for index, slot in enumerate(storyboard.slots):
        if on_progress:
            on_progress(index, len(storyboard.slots), slot.substep_id, slot.scene_title)
        picture = _picture(storyboard, slot.substep_id, slot.model_dump(), "svg")
        sequence_id = f"visual-{slot.substep_id.replace('.', '-')}"
        svg = _normalise_svg(picture.svg)
        motions = _animations(picture.motions)
        errors = _problems(sequence_id, svg, motions)
        attempts = 0
        while errors and attempts < settings.max_review_attempts:
            attempts += 1
            picture = _picture(
                storyboard,
                slot.substep_id,
                {
                    "storyboard": slot.model_dump(),
                    "rejected_svg": svg,
                    "validation_errors": errors,
                },
                "svg-correction",
            )
            svg = _normalise_svg(picture.svg)
            motions = _animations(picture.motions)
            errors = _problems(sequence_id, svg, motions)
        if errors:
            raise RuntimeError(
                f"OpenAI SVG for {storyboard.title} {slot.substep_id} failed validation: {'; '.join(errors)}"
            )
        if frame_dir:
            destination = frame_dir / f"{slot.substep_id}.svg"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(svg, encoding="utf-8")
        sequences.append(
            VisualSequence(
                id=sequence_id,
                visualZoom=1,
                html=svg,
                css="",
                variables={},
                animations=motions,
            )
        )
        if on_progress:
            on_progress(index + 1, len(storyboard.slots), slot.substep_id, slot.scene_title)
    symbol_visuals = _symbols(storyboard, symbols)
    return VisualSequences(
        topic_id=storyboard.topic_id,
        mainSteps=[sequences[0:3], sequences[3:6], sequences[6:9]],
        symbolVisuals=symbol_visuals,
        requires_interactive_3d=any(slot.visual.requires_interactive_3d for slot in storyboard.slots),
        notes=[],
    )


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


def _problems(sequence_id: str, svg: str, animations: list[SequenceAnimation]) -> list[str]:
    from pipeline.quality_checker import _check_svg

    lowered = svg.lower()
    problems = [item.detail or item.name for item in _check_svg(sequence_id, svg) if not item.passed]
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
    missing = [item.target for item in animations if item.target.startswith("#") and item.target[1:] not in svg]
    if missing:
        problems.append("motion targets missing from the SVG: " + ", ".join(missing))
    return problems
