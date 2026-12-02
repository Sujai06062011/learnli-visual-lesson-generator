"""Original 680×420 SVG sequences for the LearnLI visual runtime.

Animations are Web Animations API keyframes. The template plays them and
restarts them; CSS @keyframes are avoided because the runtime rewrites selectors.
"""

from __future__ import annotations

import json
from pathlib import Path

from schemas.models import SequenceAnimation, Storyboard, SymbolHelp, SymbolVisual, VisualPlan, VisualSequence, VisualSequences
from services.textutil import clip, xml_escape

_INK = "#173D59"
_MUTED = "#5C7386"
_TEAL = "#0F6E6B"
_LINE = "#C5D4E0"


def generate(storyboard: Storyboard, symbols: list[SymbolHelp]) -> VisualSequences:
    sequences: list[VisualSequence] = []
    notes: list[str] = []
    requires_3d = False
    for slot in storyboard.slots:
        if slot.visual.requires_interactive_3d:
            requires_3d = True
            notes.append(f"{slot.substep_id} is a 2D schematic. Interactive 3D is flagged for a later Three.js view.")
        sid = "v" + slot.substep_id.replace(".", "")
        sequences.append(_sequence(sid, slot.scene_title, slot.visual, slot.timing_ms))
    grouped = [sequences[0:3], sequences[3:6], sequences[6:9]]
    symbol_visuals = {item.symbol: _symbol_visual(item) for item in symbols[:6]}
    return VisualSequences(
        topic_id=storyboard.topic_id,
        mainSteps=grouped,
        symbolVisuals=symbol_visuals,
        requires_interactive_3d=requires_3d,
        notes=notes,
    )


def _sequence(sid: str, title: str, plan: VisualPlan, timing: int) -> VisualSequence:
    if plan.family in {"galvanic", "half_cell", "electrolysis", "battery", "fuel", "corrosion"}:
        body, animations = _apparatus(sid, plan)
    elif plan.family == "nernst":
        body, animations = _nernst(sid, plan)
    elif plan.family == "conductivity":
        body, animations = _conductivity(sid, plan)
    elif plan.family == "wave":
        body, animations = _wave(sid, plan)
    else:
        body, animations = _cards(sid, plan)
    subtitle = clip(plan.caption, 78)
    equation = ""
    if plan.phase in {5, 6, 8} and plan.equation and plan.family != "nernst":
        equation = _text(sid, "equation", 340, 392, plan.equation, 15, "700", _TEAL, width=620)
        subtitle = ""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="680" height="420" viewBox="0 0 680 420" role="img" aria-label="{xml_escape(clip(title, 120))}">
<rect width="680" height="420" fill="#FFFFFF"/>
{_text(sid, "title", 340, 30, title, 16, "700", _INK, width=620)}
{_text(sid, "sub", 340, 52, subtitle, 12, "500", _MUTED, width=620) if subtitle else ""}
{body}
{equation}
</svg>"""
    return VisualSequence(
        id=f"visual-{sid[1]}-{sid[2]}",
        visualZoom=1,
        html=svg,
        css="",
        variables={"durationMs": timing},
        animations=animations,
    )


def _text(
    sid: str,
    name: str,
    x: int,
    y: int,
    value: str,
    size: int,
    weight: str,
    fill: str,
    anchor: str = "middle",
    width: int = 600,
) -> str:
    if not value:
        return ""
    limit = max(8, int(width / (size * 0.56)))
    return (
        f'<text id="{sid}-{name}" x="{x}" y="{y}" text-anchor="{anchor}" '
        f'font-family="Georgia, serif" font-size="{size}" font-weight="{weight}" fill="{fill}">'
        f"{xml_escape(clip(value, limit))}</text>"
    )


def _apparatus(sid: str, plan: VisualPlan) -> tuple[str, list[SequenceAnimation]]:
    left_opacity = "1" if plan.highlight in {"none", "left", "both", "equation"} else "0.35"
    right_opacity = "1" if plan.highlight in {"none", "right", "both", "equation"} else "0.35"
    parts = [
        f'<g id="{sid}-left" opacity="{left_opacity}">',
        '<rect x="86" y="176" width="150" height="118" rx="8" fill="#E7F4FB" stroke="#7EA9C2" stroke-width="2"/>',
        '<rect x="148" y="132" width="16" height="92" rx="2" fill="#8B939C" stroke="#334155"/>',
        _text(sid, "leftlabel", 156, 122, plan.left_label or "Left", 14, "700", _INK, width=140),
        _text(sid, "leftsol", 156, 312, _solution(plan.left_label), 12, "600", _MUTED, width=140),
        "</g>",
        f'<g id="{sid}-right" opacity="{right_opacity}">',
        '<rect x="444" y="176" width="150" height="118" rx="8" fill="#E7F4FB" stroke="#7EA9C2" stroke-width="2"/>',
        '<rect x="516" y="132" width="16" height="92" rx="2" fill="#C47B3A" stroke="#7C4A12"/>',
        _text(sid, "rightlabel", 524, 122, plan.right_label or "Right", 14, "700", _INK, width=140),
        _text(sid, "rightsol", 524, 312, _solution(plan.right_label), 12, "600", _MUTED, width=140),
        "</g>",
        f'<path id="{sid}-wire" d="M164 132 H516" fill="none" stroke="#334155" stroke-width="3"/>',
    ]
    animations: list[SequenceAnimation] = [
        SequenceAnimation(
            target=f"#{sid}-left",
            keyframes=[{"opacity": 0.2}, {"opacity": float(left_opacity)}],
            duration=700,
        )
    ]
    if plan.show_bridge:
        bridge_opacity = "1" if plan.highlight in {"bridge", "both", "none", "equation"} else "0.4"
        parts.append(
            f'<path id="{sid}-bridge" d="M250 214 Q340 286 430 214" fill="none" stroke="#B45309" stroke-width="7" stroke-linecap="round" opacity="{bridge_opacity}"/>'
        )
        parts.append(_text(sid, "bridgelabel", 340, 308, "Salt bridge" if plan.show_bridge else "", 12, "700", "#9A3412", width=120))
    if plan.show_meter:
        parts.append(f'<circle id="{sid}-meter" cx="340" cy="132" r="18" fill="#FFFFFF" stroke="{_TEAL}" stroke-width="2"/>')
        parts.append(_text(sid, "volt", 340, 136, "V", 12, "700", _TEAL, width=20))
    if plan.show_battery or plan.family == "electrolysis":
        parts.append(f'<rect id="{sid}-cell" x="312" y="78" width="56" height="22" rx="4" fill="#123044"/>')
        parts.append(_text(sid, "celllabel", 340, 94, "Cell", 11, "700", "#FFFFFF", width=48))
    if plan.show_electrons:
        parts.append(f'<circle id="{sid}-electron" cx="190" cy="132" r="7" fill="#F59E0B" stroke="#B45309"/>')
        animations.append(
            SequenceAnimation(
                target=f"#{sid}-electron",
                keyframes=[{"transform": "translateX(0px)"}, {"transform": "translateX(250px)"}],
                duration=1600,
                delay=200,
            )
        )
    if plan.family == "corrosion":
        parts.append(f'<path id="{sid}-surface" d="M70 250 H610" stroke="#64748B" stroke-width="4"/>')
        parts.append(_text(sid, "site", 200, 242, plan.left_label or "Metal", 13, "700", _INK, width=120))
    if plan.phase >= 4 and plan.caption:
        parts.append(_text(sid, "note", 340, 348, plan.caption, 13, "600", _TEAL, width=600))
    if plan.family == "electrolysis":
        parts.append(_text(sid, "mode", 340, 168, "External source drives the change", 12, "600", _MUTED, width=280))
    return "\n".join(part for part in parts if part), animations


def _solution(label: str) -> str:
    if label in {"Zn", "Cu", "Ag", "Fe", "Ni", "Pb", "Mg"}:
        return f"{label} solution"
    return ""


def _nernst(sid: str, plan: VisualPlan) -> tuple[str, list[SequenceAnimation]]:
    bars = []
    animations: list[SequenceAnimation] = []
    heights = (70, 110, 150) if plan.phase < 4 else (120, 90, 60) if plan.phase < 7 else (90, 130, 70)
    labels = plan.cards or ["Reactants", "Quotient Q", "Cell potential"]
    for index, (height, label) in enumerate(zip(heights, labels)):
        x = 120 + index * 180
        y = 300 - height
        bars.append(
            f'<rect id="{sid}-bar{index}" x="{x}" y="{y}" width="72" height="{height}" rx="6" fill="#D7EEF8" stroke="#0F6E6B"/>'
        )
        bars.append(_text(sid, f"barlabel{index}", x + 36, 324, label, 12, "600", _INK, width=150))
        animations.append(
            SequenceAnimation(
                target=f"#{sid}-bar{index}",
                keyframes=[{"opacity": 0.15}, {"opacity": 1}],
                duration=800,
                delay=index * 180,
            )
        )
    if plan.equation:
        bars.append(_text(sid, "nernst", 340, 360, plan.equation, 14, "700", _TEAL, width=560))
    return "\n".join(bars), animations


def _conductivity(sid: str, plan: VisualPlan) -> tuple[str, list[SequenceAnimation]]:
    parts = [
        '<rect x="170" y="120" width="340" height="180" rx="16" fill="#F4FBFD" stroke="#7EA9C2" stroke-width="2"/>',
        '<rect x="230" y="150" width="18" height="120" rx="3" fill="#94A3B8"/>',
        '<rect x="432" y="150" width="18" height="120" rx="3" fill="#94A3B8"/>',
        _text(sid, "cellname", 340, 112, "Conductivity cell", 14, "700", _INK, width=280),
        _text(sid, "ions", 340, 214, "Ions carry the current", 14, "600", _TEAL, width=240),
    ]
    animations = [
        SequenceAnimation(
            target=f"#{sid}-ions",
            keyframes=[{"opacity": 0.2}, {"opacity": 1}],
            duration=900,
        )
    ]
    if plan.phase >= 3:
        parts.append(f'<circle id="{sid}-ion" cx="270" cy="210" r="8" fill="#0EA5E9"/>')
        animations.append(
            SequenceAnimation(
                target=f"#{sid}-ion",
                keyframes=[{"transform": "translateX(0px)"}, {"transform": "translateX(120px)"}],
                duration=1400,
            )
        )
    if plan.caption:
        parts.append(_text(sid, "cap2", 340, 340, plan.caption, 13, "600", _MUTED, width=600))
    return "\n".join(parts), animations


def _wave(sid: str, plan: VisualPlan) -> tuple[str, list[SequenceAnimation]]:
    parts = [
        f'<path id="{sid}-axis" d="M60 230 H620" stroke="{_LINE}" stroke-width="2"/>',
        f'<path id="{sid}-wave" d="M60 230 C 110 150, 150 150, 200 230 S 290 310, 340 230 S 430 150, 480 230 S 570 310, 620 230" fill="none" stroke="{_TEAL}" stroke-width="3"/>',
        _text(sid, "dir", 600, 214, "Travel", 12, "700", _INK, width=70),
    ]
    cards = plan.cards or [plan.caption or "Wave"]
    for index, card in enumerate(cards[:3]):
        x = 80 + index * 200
        parts.append(f'<rect x="{x}" y="78" width="170" height="54" rx="8" fill="#F8FAFC" stroke="{_LINE}"/>')
        parts.append(_text(sid, f"card{index}", x + 85, 110, card, 12, "600", _INK, width=150))
    animations = [
        SequenceAnimation(
            target=f"#{sid}-wave",
            keyframes=[{"opacity": 0.25}, {"opacity": 1}],
            duration=900,
        )
    ]
    return "\n".join(parts), animations


def _cards(sid: str, plan: VisualPlan) -> tuple[str, list[SequenceAnimation]]:
    parts: list[str] = []
    animations: list[SequenceAnimation] = []
    cards = plan.cards or [plan.caption or "Section idea", "What changes", "What to check"]
    focus = plan.phase % 3
    for index, card in enumerate(cards[:3]):
        x = 46 + index * 210
        fill = "#E7F6F2" if index == focus else "#F8FAFC"
        parts.append(f'<rect id="{sid}-card{index}" x="{x}" y="120" width="190" height="150" rx="14" fill="{fill}" stroke="{_LINE}"/>')
        parts.append(_text(sid, f"kicker{index}", x + 95, 156, f"Point {index + 1}", 12, "700", _TEAL, width=160))
        parts.append(_text(sid, f"body{index}", x + 95, 196, card, 13, "600", _INK, width=160))
        animations.append(
            SequenceAnimation(
                target=f"#{sid}-card{index}",
                keyframes=[{"opacity": 0.15}, {"opacity": 1}],
                duration=700,
                delay=index * 160,
            )
        )
    if plan.caption:
        parts.append(_text(sid, "foot", 340, 340, plan.caption, 13, "600", _MUTED, width=600))
    return "\n".join(parts), animations


def _symbol_visual(symbol: SymbolHelp) -> SymbolVisual:
    safe = "".join(character if character.isalnum() else "x" for character in symbol.symbol)[:12] or "sym"
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 270" role="img" aria-label="{xml_escape(symbol.visual_heading or symbol.symbol)}">
<rect width="440" height="270" fill="#FFFFFF"/>
<text id="sym-{safe}" x="220" y="120" text-anchor="middle" font-family="Georgia, serif" font-size="42" font-weight="700" fill="#173D59">{xml_escape(symbol.symbol)}</text>
<text x="220" y="180" text-anchor="middle" font-family="Georgia, serif" font-size="14" fill="#5C7386">{xml_escape(clip(symbol.meaning, 80))}</text>
</svg>"""
    return SymbolVisual(
        visualZoom=1,
        html=svg,
        animations=[
            SequenceAnimation(
                target=f"#sym-{safe}",
                keyframes=[{"opacity": 0.2}, {"opacity": 1}],
                duration=800,
            )
        ],
    )


def save_visuals(visuals: VisualSequences, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(visuals.model_dump_json(indent=2), encoding="utf-8")


def load_visuals(path: Path) -> VisualSequences:
    return VisualSequences.model_validate(json.loads(path.read_text(encoding="utf-8")))
