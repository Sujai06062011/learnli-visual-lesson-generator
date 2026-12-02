"""Storyboards that tell the SVG stage exactly what it may draw."""

from __future__ import annotations

import json
import re
from pathlib import Path

from schemas.models import LessonContent, SceneObject, Storyboard, StorySlot, TopicOutline, VisualPlan
from services.textutil import clip, squash

_FAMILIES = (
    ("nernst", ("nernst",)),
    ("conductivity", ("conductance", "conductivity", "kohlrausch", "molar conductivity")),
    ("electrolysis", ("electrolysis", "electrolytic")),
    ("battery", ("battery", "batteries")),
    ("fuel", ("fuel cell",)),
    ("corrosion", ("corrosion", "rust")),
    ("galvanic", ("galvanic", "daniell", "electrochemical cell", "voltaic")),
    ("half_cell", ("electrode potential", "standard potential", "hydrogen electrode")),
    ("wave", ("electromagnetic", "wave", "oscillat")),
    ("optics", ("lens", "mirror", "refraction", "ray diagram")),
    ("circuit", ("ohm", "circuit", "resistance", "kirchhoff")),
    ("motion", ("velocity", "acceleration", "projectile", "newton")),
)


def generate(topic: TopicOutline, lesson: LessonContent) -> Storyboard:
    blob = " ".join(topic.source_paragraphs).lower() + " " + topic.title.lower()
    family = _family(topic.title, blob)
    metals = _metals(blob)
    left, right = _electrodes(blob, metals)
    show_bridge = "salt bridge" in blob
    show_meter = "voltmeter" in blob or "potentiometer" in blob
    show_battery = family in {"electrolysis", "battery"} or "external" in blob and "battery" in blob
    electrons = _electron_direction(blob, left, right)
    objects = _objects(blob, left, right, show_bridge, show_meter)
    slots: list[StorySlot] = []
    flat = [sub for step in lesson.steps for sub in step.substeps]
    for index, substep in enumerate(flat):
        equation = ""
        if index in {5, 8} or family == "nernst":
            equation = _first_equation(lesson)
        caption = clip(substep.teacher_explanation or substep.heading, 110)
        cards = _cards(substep.teacher_explanation)
        visual = VisualPlan(
            family=family,
            phase=index,
            left_label=left,
            right_label=right,
            show_bridge=show_bridge,
            show_meter=show_meter,
            show_battery=show_battery,
            show_electrons=electrons != "none" and index in {3, 4, 8},
            electron_direction=electrons if electrons != "none" else "none",
            highlight=_highlight(index, show_bridge),
            caption=caption,
            equation=equation,
            callouts=[item.name for item in objects[:4]],
            cards=cards,
            requires_interactive_3d=topic.requires_interactive_3d,
        )
        slots.append(
            StorySlot(
                substep_id=substep.id,
                scene_title=substep.heading,
                learning_objective=lesson.learning_objectives[0] if lesson.learning_objectives else topic.title,
                scientific_explanation=substep.teacher_explanation,
                objects=objects,
                initial_state="Components are labeled before the process is shown." if index == 0 else "The previous substep's arrangement.",
                intermediate_states=[f"Phase {index + 1}: {visual.highlight} is emphasised."],
                final_state=caption,
                animation=_animation_text(visual),
                labels=[label for label in (left, right, *visual.callouts) if label],
                arrows=["Electron flow along the external path"] if visual.show_electrons else [],
                measurements=[equation] if equation else [],
                timing_ms=1500 + index * 80,
                narration=substep.description,
                expected_observation=substep.observation or caption,
                accuracy_checklist=_checklist(visual, topic),
                source_pages=substep.printed_pages or substep.source_pages,
                equation=equation,
                visual=visual,
            )
        )
    return Storyboard(topic_id=topic.id, title=topic.title, slots=slots)


def _family(title: str, blob: str) -> str:
    """The section title wins, so a mention of the other cell type does not relabel the diagram."""
    titled = title.lower()
    for name, words in _FAMILIES:
        if any(word in titled for word in words):
            return name
    for name, words in _FAMILIES:
        if any(word in blob for word in words):
            return name
    return "concept"


def _metals(blob: str) -> list[str]:
    found: list[str] = []
    for metal in ("Zn", "Cu", "Ag", "Fe", "Ni", "Pb", "Mg", "Al", "Pt", "H"):
        if re.search(rf"\b{metal}\b", blob, re.I):
            label = metal if metal != "H" else "H"
            if label not in found:
                found.append(label)
    return found


def _electrodes(blob: str, metals: list[str]) -> tuple[str, str]:
    left = metals[0] if metals else ""
    right = metals[1] if len(metals) > 1 else ""
    if not left and "anode" in blob:
        left = "Anode"
    if not right and "cathode" in blob:
        right = "Cathode"
    if "zinc" in blob and not left:
        left = "Zn"
    if "copper" in blob and not right:
        right = "Cu"
    return left, right


def _electron_direction(blob: str, left: str, right: str) -> str:
    if "electron" not in blob:
        return "none"
    if "anode" in blob and "cathode" in blob:
        return "left_to_right"
    if left and right and ("flow" in blob or "from" in blob):
        return "left_to_right"
    return "none"


def _objects(blob: str, left: str, right: str, bridge: bool, meter: bool) -> list[SceneObject]:
    objects: list[SceneObject] = []
    if left:
        objects.append(SceneObject(name=left, role="left electrode"))
    if right:
        objects.append(SceneObject(name=right, role="right electrode"))
    if bridge:
        objects.append(SceneObject(name="Salt bridge", role="ion path"))
    if meter:
        objects.append(SceneObject(name="Voltmeter", role="measurement"))
    if "electron" in blob:
        objects.append(SceneObject(name="Electron", role="external flow"))
    if "ion" in blob:
        objects.append(SceneObject(name="Ion", role="charge carrier"))
    if not objects:
        objects.append(SceneObject(name="System", role="topic"))
    return objects


def _highlight(index: int, bridge: bool) -> str:
    order = ["none", "left", "bridge" if bridge else "right", "both", "both", "none", "equation", "none", "both"]
    return order[index]


def _animation_text(visual: VisualPlan) -> str:
    if visual.requires_interactive_3d:
        return "A 2D schematic only. This idea needs a later interactive 3D view."
    if visual.show_electrons and visual.electron_direction == "left_to_right":
        return "Move the electron marker from the left electrode toward the right electrode along the wire."
    if visual.highlight == "equation":
        return "Reveal the extracted equation after the apparatus is in place."
    return "Reveal the labels for this substep, then hold the final arrangement."


def _cards(text: str) -> list[str]:
    parts = [squash(part) for part in re.split(r"[.;]", text) if len(squash(part)) > 12]
    cards = [clip(part, 70) for part in parts[:3]]
    while len(cards) < 3 and parts:
        cards.append(clip(parts[-1], 70))
    return cards[:3]


def _first_equation(lesson: LessonContent) -> str:
    for line in lesson.equation_text.splitlines():
        if line and not line.startswith("This section does not"):
            return clip(line, 78)
    return ""


def _checklist(visual: VisualPlan, topic: TopicOutline) -> list[str]:
    checks = [
        "Labels are limited to words present in the extracted section or standard names of parts the section names.",
        "The equation, if shown, is copied from the extracted equations.",
    ]
    if visual.show_electrons:
        checks.append("Electron motion is drawn only because the section discusses electrons and the two electrodes.")
    if topic.requires_interactive_3d:
        checks.append("Flagged for a future Three.js view. This SVG is a flat schematic.")
    return checks


def save_storyboard(storyboard: Storyboard, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(storyboard.model_dump_json(indent=2), encoding="utf-8")


def load_storyboard(path: Path) -> Storyboard:
    return Storyboard.model_validate(json.loads(path.read_text(encoding="utf-8")))
