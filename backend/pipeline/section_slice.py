"""Cut one numbered section out of an extracted chapter.

This is boundary detection for a requested section. It does not decide
which topics a chapter contains.
"""

from __future__ import annotations

import re

from services.textutil import squash


def slice_section(extracted: dict, number: str) -> dict:
    """Return the teaching text from `number` until the next section of the same depth."""
    start = re.compile(rf"^{re.escape(number)}(?:\s+|$)", re.I)
    prefix, _, leaf = number.rpartition(".")
    # 2.6.1 stays inside 2.6. The next section, such as 2.7, ends the slice.
    end = re.compile(rf"^{re.escape(prefix)}\.(?!{re.escape(leaf)}(?:\s|$|\.))(\d+)\b", re.I)
    inside = False
    stopped_before = ""
    headings: list[str] = []
    teaching: list[dict] = []
    examples: list[dict] = []
    excluded_exercises: list[dict] = []
    pages: list[int] = []
    printed_pages: list[int] = []

    def remember(page: dict) -> None:
        number_value = page.get("page_number")
        printed = page.get("printed_page")
        if number_value and number_value not in pages:
            pages.append(number_value)
        if printed and printed not in printed_pages:
            printed_pages.append(printed)

    for page in extracted.get("pages") or []:
        label = {"pdf_page": page.get("page_number"), "printed_page": page.get("printed_page")}
        blocks = page.get("blocks") or []
        if not blocks and inside and (page.get("text") or "").strip():
            teaching.append({**label, "text": page.get("text")})
            remember(page)
            continue
        for block in blocks:
            text = squash(block.get("text") or "")
            if not text:
                continue
            role = block.get("role") or "concept"
            if role == "heading" or block.get("kind") == "marker":
                if end.match(text) or text.lower() == "exercises":
                    if inside:
                        stopped_before = text
                        inside = False
                        break
                if start.match(text) and "exercise" not in text.lower():
                    inside = True
                    headings.append(text)
                    remember(page)
                    continue
            if not inside:
                continue
            remember(page)
            item = {**label, "text": text}
            if role == "heading":
                headings.append(text)
            elif role == "exercise":
                excluded_exercises.append(item)
            elif role == "example":
                examples.append(item)
            elif role == "concept":
                teaching.append(item)
        if stopped_before:
            break
        if inside:
            for equation in page.get("equations") or []:
                expression = squash(equation.get("expression") or "")
                if not expression or equation.get("role") not in (None, "concept"):
                    continue
                teaching.append({**label, "text": f"Equation: {expression}"})

    if not teaching and not examples:
        raise RuntimeError(f"Section {number} was not found in the extracted chapter.")
    return {
        "section_number": number,
        "title": headings[0] if headings else number,
        "headings": headings,
        "pdf_pages": pages,
        "printed_pages": printed_pages,
        "teaching": teaching,
        "worked_examples": examples,
        "excluded_exercises": excluded_exercises,
        "stopped_before": stopped_before,
    }
