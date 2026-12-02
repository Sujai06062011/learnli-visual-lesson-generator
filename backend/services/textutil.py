"""Small text helpers shared by the pipeline."""

from __future__ import annotations

import re
import unicodedata

_SYMBOL_FONT = {
    "a": "α",
    "b": "β",
    "g": "γ",
    "d": "δ",
    "e": "ε",
    "h": "η",
    "q": "θ",
    "l": "λ",
    "m": "μ",
    "p": "π",
    "r": "ρ",
    "s": "σ",
    "t": "τ",
    "f": "φ",
    "w": "ω",
    "D": "Δ",
    "F": "Φ",
    "G": "Γ",
    "L": "Λ",
    "P": "Π",
    "S": "Σ",
    "W": "Ω",
    "®": "→",
}


# Adobe Symbol bytes that are not the same character in Unicode.
_SYMBOL_BYTES = {
    0x22: "∀",
    0x24: "∃",
    0x27: "∋",
    0x2A: "∗",
    0x2D: "−",
    0x40: "≅",
    0x41: "Α",
    0x42: "Β",
    0x43: "Χ",
    0x44: "Δ",
    0x45: "Ε",
    0x46: "Φ",
    0x47: "Γ",
    0x48: "Η",
    0x49: "Ι",
    0x4A: "ϑ",
    0x4B: "Κ",
    0x4C: "Λ",
    0x4D: "Μ",
    0x4E: "Ν",
    0x4F: "Ο",
    0x50: "Π",
    0x51: "Θ",
    0x52: "Ρ",
    0x53: "Σ",
    0x54: "Τ",
    0x55: "Υ",
    0x56: "ς",
    0x57: "Ω",
    0x58: "Ξ",
    0x59: "Ψ",
    0x5A: "Ζ",
    0x61: "α",
    0x62: "β",
    0x63: "χ",
    0x64: "δ",
    0x65: "ε",
    0x66: "φ",
    0x67: "γ",
    0x68: "η",
    0x69: "ι",
    0x6A: "ϕ",
    0x6B: "κ",
    0x6C: "λ",
    0x6D: "μ",
    0x6E: "ν",
    0x6F: "ο",
    0x70: "π",
    0x71: "θ",
    0x72: "ρ",
    0x73: "σ",
    0x74: "τ",
    0x75: "υ",
    0x76: "ϖ",
    0x77: "ω",
    0x78: "ξ",
    0x79: "ψ",
    0x7A: "ζ",
    0xA5: "∞",
    0xB0: "°",
    0xB4: "×",
    0xB7: "·",
    0xE6: "(",
    0xE7: "|",
    0xE8: ")",
    0xE9: "[",
    0xEA: "|",
    0xEB: "]",
    0xF6: "∫",
    0xF7: "∫",
    0xF8: "|",
}


def map_symbol_font(text: str, font: str) -> str:
    if not text:
        return ""
    symbol_font = "symbol" in font.lower() or "math" in font.lower()
    pieces: list[str] = []
    for character in text:
        code = ord(character)
        if code == 0xF8E7:
            pieces.append("—")
            continue
        if 0xF000 <= code <= 0xF0FF:
            byte = code - 0xF000
            pieces.append(_SYMBOL_BYTES.get(byte, character if byte < 32 else chr(byte)))
            continue
        if symbol_font and character in _SYMBOL_FONT:
            pieces.append(_SYMBOL_FONT[character])
            continue
        if character == "®":
            pieces.append("→")
            continue
        pieces.append(character)
    # NCERT draws the reaction arrow as the Symbol pair ¾®. The registered mark
    # is already an arrow, so the three-quarter glyph is only the arrow shaft.
    return "".join(pieces).replace("¾→", "→").replace("¾®", "→")


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def safe_name(value: str, fallback: str = "Untitled") -> str:
    cleaned = unicodedata.normalize("NFKC", value or "")
    cleaned = cleaned.replace("/", " ").replace("\\", " ")
    cleaned = re.sub(r'[<>:"|?*\x00-\x1f]', "", cleaned)
    cleaned = squash(cleaned).rstrip(".")
    return (cleaned[:80] or fallback).strip()


def slug(value: str) -> str:
    base = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-zA-Z0-9]+", "-", base).strip("-").lower()
    return (base[:60] or "topic")


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.?!])\s+", squash(text))
    return [part.strip() for part in parts if len(part.strip()) > 40]


def clip(text: str, limit: int) -> str:
    text = squash(text)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def js_literal(data: object) -> str:
    import json

    raw = json.dumps(data, ensure_ascii=True, indent=2)
    return raw.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def normalise_equation(text: str) -> str:
    value = text.lower().replace("®", "→").replace("->", "→")
    value = value.replace(" ", "")
    value = value.replace("−", "-").replace("–", "-")
    return value


def looks_like_equation(text: str) -> bool:
    compact = squash(text)
    if len(compact) < 3 or len(compact) > 160:
        return False
    lowered = compact.lower()
    if lowered.startswith(("fig.", "fig ", "figure", "table", "solution", "example")):
        return False
    has_arrow = any(token in compact for token in ("→", "->", "⇌"))
    has_equals = "=" in compact
    if not has_arrow and not has_equals:
        return False
    words = compact.split()
    letters = sum(character.isalpha() for character in compact)
    if len(words) > 12 and not has_arrow:
        return False
    if letters > 70 and not has_arrow:
        return False
    return True


def usable_equation(text: str) -> bool:
    """Keep an extracted line only when it still reads as a relation."""
    compact = squash(text)
    if not looks_like_equation(compact):
        return False
    if any(0xE000 <= ord(character) <= 0xF8FF for character in compact):
        return False
    if sum(character.isalnum() for character in compact) < 3:
        return False
    if "=" in compact:
        left = compact.split("=", 1)[0].strip(" :,-")
        if not left or len(left) > 18 or not any(character.isalpha() for character in left):
            return False
        if left.lower().startswith(("the ", "with ", "substitut", "reaction", "for ", "if ")):
            return False
    return True


BOILERPLATE = {
    "objectives",
    "summary",
    "exercises",
    "exercise",
    "intext questions",
    "example",
    "solution",
    "answers",
    "unit",
    "chemistry",
    "physics",
    "contents",
    "reprint",
}


def is_boilerplate_heading(text: str) -> bool:
    cleaned = squash(text).lower().rstrip(":")
    if cleaned in BOILERPLATE:
        return True
    return bool(re.match(r"^(example|solution|intext|exercise|summary)\b", cleaned))
