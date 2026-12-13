"""Extract text, headings, equations, tables, and figures from a chapter PDF.

NCERT-style files often paint the same glyph more than once and encode
reaction arrows in a private glyph. Those cases are cleaned here and recorded
as warnings instead of being dropped.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pymupdf

from services.textutil import (
    is_boilerplate_heading,
    looks_like_equation,
    map_symbol_font,
    squash,
)

PRINT_FOOTER_Y = 40


class PdfRejected(ValueError):
    pass


def _spans(page: pymupdf.Page) -> list[dict]:
    raw = page.get_text("dict")
    spans: list[dict] = []
    for block in raw["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            for span in line["spans"]:
                text = map_symbol_font(span["text"], span["font"])
                if not text.strip():
                    continue
                spans.append(
                    {
                        "text": text,
                        "bbox": span["bbox"],
                        "size": span["size"],
                        "font": span["font"],
                    }
                )
    spans.sort(key=lambda item: (round(item["bbox"][1], 1), round(item["bbox"][0], 1)))
    unique: list[dict] = []
    for span in spans:
        if unique:
            previous = unique[-1]
            same_place = (
                abs(previous["bbox"][0] - span["bbox"][0]) < 2.2
                and abs(previous["bbox"][1] - span["bbox"][1]) < 2.2
                and previous["text"] == span["text"]
            )
            if same_place:
                continue
        unique.append(span)
    return unique


def _attach_scripts(grouped: list[dict]) -> list[dict]:
    """Join a smaller charge or subscript that sits on the same printed line."""
    hosts = [group for group in grouped if group["base_size"] >= 9]
    scripts = [group for group in grouped if group["base_size"] < 9]
    consumed: set[int] = set()
    for script in scripts:
        left = min(span["bbox"][0] for span in script["spans"])
        right = max(span["bbox"][2] for span in script["spans"])
        target = None
        closest = 4.0
        for host in hosts:
            if abs(script["y"] - host["y"]) > 8:
                continue
            gap = min(
                min(abs(left - span["bbox"][2]), abs(span["bbox"][0] - right))
                for span in host["spans"]
            )
            if gap < closest:
                target = host
                closest = gap
        if target is None:
            continue
        target["spans"].extend(script["spans"])
        target["x1"] = max(target["x1"], right)
        consumed.add(id(script))
    return [group for group in grouped if id(group) not in consumed]


def _lines(spans: list[dict]) -> list[dict]:
    grouped: list[dict] = []
    for span in spans:
        y = span["bbox"][1]
        placed = False
        for group in grouped:
            if abs(y - group["y"]) > 3.4:
                continue
            if abs(span["size"] - group["base_size"]) > 1.25:
                continue
            gap = span["bbox"][0] - group["x1"]
            if gap > 42:
                continue
            group["spans"].append(span)
            group["x1"] = max(group["x1"], span["bbox"][2])
            placed = True
            break
        if not placed:
            grouped.append(
                {
                    "y": y,
                    "x1": span["bbox"][2],
                    "base_size": span["size"],
                    "spans": [span],
                }
            )
    grouped = _attach_scripts(grouped)
    lines: list[dict] = []
    for group in grouped:
        accepted: list[dict] = []
        for span in sorted(group["spans"], key=lambda item: (-len(item["text"].strip()), item["bbox"][0])):
            text = span["text"].strip()
            if not text:
                continue
            replaced = False
            kept: list[dict] = []
            skip = False
            for item in accepted:
                close = abs(item["bbox"][0] - span["bbox"][0]) < 36
                if close and text in item["text"]:
                    skip = True
                    break
                if close and item["text"] in text and len(text) > len(item["text"]):
                    replaced = True
                    continue
                kept.append(item)
            if skip:
                continue
            if replaced:
                accepted = kept
            accepted.append(span)
        accepted.sort(key=lambda item: item["bbox"][0])
        pieces: list[str] = []
        previous_x1 = None
        for span in accepted:
            chunk = span["text"].strip()
            if previous_x1 is not None and span["bbox"][0] - previous_x1 > 1.6:
                pieces.append(" ")
            pieces.append(chunk)
            previous_x1 = span["bbox"][2]
        text = squash("".join(pieces))
        if not text:
            continue
        size = max(span["size"] for span in accepted)
        lines.append(
            {
                "text": text,
                "y": group["y"],
                "x": accepted[0]["bbox"][0],
                "size": size,
                "font": accepted[0]["font"],
            }
        )
    return lines


def _printed_page(lines: list[dict], height: float) -> int | None:
    for line in lines:
        if line["y"] < height - 92:
            continue
        if len(line["text"]) > 28:
            continue
        match = re.search(r"\b(\d{2,3})\b", line["text"])
        if match and re.fullmatch(r"[A-Za-z]*\s*\d{2,3}", line["text"]):
            return int(match.group(1))
    return None


def _is_footer(line: dict, height: float) -> bool:
    if line["y"] < height - 92:
        return False
    text = line["text"].lower()
    if text.startswith("reprint"):
        return True
    if re.fullmatch(r"\d{1,3}", line["text"]):
        return True
    if text in {"chemistry", "physics"}:
        return True
    return False


def inspect_pdf(path: Path) -> dict:
    _reject_invalid(path)
    document = pymupdf.open(path)
    try:
        if document.needs_pass or document.is_encrypted:
            raise PdfRejected("This PDF is encrypted. Upload a chapter file that does not require a password.")
        if document.page_count < 1:
            raise PdfRejected("The PDF has no pages.")
        title, number = _chapter_identity(document)
        warnings: list[str] = []
        if not title:
            warnings.append("A chapter title was not found in the opening pages.")
        return {
            "page_count": document.page_count,
            "chapter_title": title or "",
            "chapter_number": number,
            "warnings": warnings,
        }
    finally:
        document.close()


def _chapter_identity(document: pymupdf.Document) -> tuple[str, int | None]:
    """Read the large title. Biology puts it after a short introduction, so the first four pages are checked."""
    candidates: list[dict] = []
    number: int | None = None
    for index in range(min(4, document.page_count)):
        for line in _lines(_spans(document[index])):
            text = line["text"].strip()
            if line["size"] >= 40 and re.fullmatch(r"\d{1,2}", text):
                number = int(text)
            label = re.fullmatch(r"(?:unit|chapter)\s+(\d{1,2})", text, re.I)
            if label and line["size"] >= 16:
                number = int(label.group(1))
                continue
            if line["size"] >= 18 and re.search(r"[A-Za-z]{4,}", text) and not is_boilerplate_heading(text):
                candidates.append({**line, "page": index, "text": text})
    if not candidates:
        return "", number
    top = max(item["size"] for item in candidates)
    lead = [item for item in candidates if item["size"] >= top - 1]
    page = lead[0]["page"]
    run = sorted((item for item in lead if item["page"] == page), key=lambda item: item["y"])
    parts: list[str] = []
    previous_y = None
    for item in run:
        if previous_y is not None and item["y"] - previous_y > 48:
            break
        parts.append(item["text"])
        previous_y = item["y"]
    return _plain_title(squash(" ".join(parts))), number


def _plain_title(text: str) -> str:
    if not text or not text.isupper():
        return text
    small = {"a", "an", "and", "for", "in", "of", "on", "the", "to"}
    words = []
    for index, word in enumerate(text.split()):
        lower = word.lower()
        words.append(lower if index and lower in small else lower.capitalize())
    return " ".join(words)


def _reject_invalid(path: Path) -> None:
    if not path.exists():
        raise PdfRejected("The uploaded file could not be found.")
    header = path.read_bytes()[:5]
    if header != b"%PDF-":
        raise PdfRejected("The file is not a PDF.")


def extract(path: Path, output_dir: Path, on_page=None) -> dict:
    _reject_invalid(path)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_dir = output_dir / "images"
    image_dir.mkdir(exist_ok=True)
    document = pymupdf.open(path)
    warnings: list[dict] = []
    pages: list[dict] = []
    arrow_replaced = False
    title, number = "", None
    try:
        if document.needs_pass or document.is_encrypted:
            raise PdfRejected("This PDF is encrypted. Upload a chapter file that does not require a password.")
        mode = "concept"
        for index, page in enumerate(document):
            payload, page_warnings, replaced, mode = _extract_page(document, page, index + 1, image_dir, mode)
            pages.append(payload)
            warnings.extend(page_warnings)
            arrow_replaced = arrow_replaced or replaced
            if on_page:
                on_page(index + 1, document.page_count)
        if arrow_replaced:
            warnings.append(
                {
                    "page": None,
                    "message": "A private arrow glyph was read as a reaction arrow (→).",
                }
            )
        title, number = _chapter_identity(document)
        _fill_printed_pages(pages)
    finally:
        document.close()
    result = {
        "page_count": len(pages),
        "chapter_title": title,
        "chapter_number": number,
        "pages": pages,
        "warnings": warnings,
    }
    (output_dir / "extracted_content.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return result


def _fill_printed_pages(pages: list[dict]) -> None:
    known = [(page["page_number"], page["printed_page"]) for page in pages if page.get("printed_page")]
    if len(known) < 2:
        return
    offsets = [printed - pdf for pdf, printed in known]
    offset = max(set(offsets), key=offsets.count)
    if offsets.count(offset) < max(2, len(offsets) // 2):
        return
    for page in pages:
        if not page.get("printed_page"):
            page["printed_page"] = page["page_number"] + offset


def _heading_groups(lines: list[dict], height: float) -> list[dict]:
    candidates = [
        line
        for line in lines
        if line["size"] >= 12.8 and line["y"] < height - 80 and not _is_footer(line, height)
    ]
    clusters: list[list[dict]] = []
    for line in candidates:
        if clusters and line["y"] - clusters[-1][-1]["y"] <= 26:
            clusters[-1].append(line)
        else:
            clusters.append([line])
    headings: list[dict] = []
    for cluster in clusters:
        kept = [item for item in cluster if not is_boilerplate_heading(item["text"])]
        tokens: list[str] = []
        seen: set[str] = set()
        for item in kept:
            for token in item["text"].split():
                key = token.lower().rstrip(":")
                if key in seen or key in {"unit", "objectives"}:
                    continue
                seen.add(key)
                tokens.append(token)
        title = squash(" ".join(tokens))
        if re.fullmatch(r"\d+\s+unit", title, flags=re.I):
            continue
        if (
            title
            and not is_boilerplate_heading(title)
            and len(title.split()) <= 10
            and len(title) <= 72
            and re.search(r"[A-Za-z]{3,}", title)
        ):
            headings.append({"text": title, "size": kept[0]["size"] if kept else cluster[0]["size"], "y": cluster[0]["y"]})
    return headings


def _marker_role(text: str) -> str | None:
    cleaned = squash(text).lower().rstrip(":")
    if cleaned.startswith("example"):
        return "example"
    if cleaned.startswith("solution"):
        return "example"
    if cleaned.startswith("intext") or cleaned.startswith("exercise") or cleaned.startswith("answer"):
        return "exercise"
    if cleaned.startswith("summary"):
        return "summary"
    if is_boilerplate_heading(text):
        return "summary"
    return None


def _is_exercise_line(text: str) -> bool:
    """A numbered problem in the body, not a section heading."""
    if not re.match(r"^\d{1,2}\.\d{1,2}\s+\S", text):
        return False
    if re.match(r"^\d{1,2}\.\d{1,2}\.\d+\s+", text):
        return False
    rest = re.sub(r"^\d{1,2}\.\d{1,2}\s+", "", text)
    if text.rstrip().endswith("?"):
        return True
    return bool(
        re.match(
            r"(arrange|calculate|can you|consider|consult|define|depict|explain|find|given|how|predict|suggest|what|which|why|write)\b",
            rest,
            re.I,
        )
    )


def _extract_page(
    document: pymupdf.Document,
    page: pymupdf.Page,
    page_number: int,
    image_dir: Path,
    mode: str = "concept",
) -> tuple[dict, list[dict], bool, str]:
    spans = _spans(page)
    lines = _lines(spans)
    height = page.rect.height
    printed = _printed_page(lines, height)
    warnings: list[dict] = []
    replaced = any("→" in line["text"] and "®" not in line["text"] for line in lines)
    body: list[str] = []
    headings = _heading_groups(lines, height)
    equations: list[dict] = []
    captions: list[str] = []
    diagram_labels: list[str] = []
    blocks: list[dict] = []
    paragraph: list[str] = []
    paragraph_role = mode

    def flush() -> None:
        if not paragraph:
            return
        text = squash(" ".join(paragraph))
        text = re.sub(r"(\w)-\s+(\w)", r"\1\2", text)
        if text:
            blocks.append({"role": paragraph_role, "text": text})
            if paragraph_role == "concept":
                body.append(text)
        paragraph.clear()

    for line in lines:
        if _is_footer(line, height):
            continue
        text = line["text"]
        if line["size"] >= 12.8 and line["y"] < height - 80:
            flush()
            marker = _marker_role(text)
            if marker:
                mode = marker
                paragraph_role = mode
                blocks.append({"role": mode, "text": text, "kind": "marker"})
            elif not is_boilerplate_heading(text):
                mode = "concept"
                paragraph_role = mode
                blocks.append({"role": "heading", "text": text})
            continue
        if mode == "concept" and _is_exercise_line(text):
            flush()
            mode = "exercise"
            paragraph_role = mode
        if text.lower().startswith(("fig.", "fig ", "figure")):
            flush()
            captions.append(text)
            continue
        if looks_like_equation(text) and mode == "concept":
            flush()
            equations.append({"expression": text.replace("®", "→"), "context": text, "role": mode})
            continue
        if line["size"] <= 9.15 and len(text) < 48 and mode == "concept":
            diagram_labels.append(text)
            continue
        if line["size"] < 9.2 and mode == "concept":
            continue
        paragraph_role = mode
        paragraph.append(text)
    flush()

    alphanumeric = sum(character.isalnum() for line in lines for character in line["text"])
    images = _save_images(document, page, page_number, image_dir, warnings)
    if alphanumeric < 40:
        ocr_text = _ocr_page(page, page_number, image_dir)
        if ocr_text:
            body.append(ocr_text)
            warnings.append(
                {
                    "page": page_number,
                    "message": "This page had very little text. OCR text was added and should be checked.",
                }
            )
        else:
            warnings.append(
                {
                    "page": page_number,
                    "message": "This page has very little extractable text and OCR did not add any.",
                }
            )
    tables = _tables(page, page_number, warnings)
    if not body and not equations and alphanumeric < 80:
        warnings.append({"page": page_number, "message": "Extraction quality on this page looks poor."})

    return (
        {
            "page_number": page_number,
            "printed_page": printed,
            "text": "\n\n".join(body),
            "headings": headings,
            "equations": equations,
            "tables": tables,
            "image_references": images,
            "figure_captions": captions,
            "diagram_labels": diagram_labels,
            "blocks": blocks,
            "warnings": [item["message"] for item in warnings if item.get("page") == page_number],
        },
        warnings,
        replaced,
        mode,
    )


def _save_images(document, page, page_number: int, image_dir: Path, warnings: list[dict]) -> list[dict]:
    saved: list[dict] = []
    page_area = page.rect.width * page.rect.height
    seen: set[int] = set()
    for info in page.get_image_info():
        xref = info.get("xref")
        bbox = info.get("bbox") or (0, 0, 0, 0)
        width = bbox[2] - bbox[0]
        height = bbox[3] - bbox[1]
        if not xref or width * height > page_area * 0.72:
            continue
        if width < 36 or height < 36 or xref in seen:
            continue
        seen.add(xref)
        try:
            extracted = document.extract_image(xref)
            filename = f"page-{page_number}-{len(saved) + 1}.{extracted.get('ext') or 'png'}"
            target = image_dir / filename
            target.write_bytes(extracted["image"])
            saved.append(
                {
                    "file": f"images/{filename}",
                    "bbox": [round(value, 1) for value in bbox],
                    "width": extracted.get("width"),
                    "height": extracted.get("height"),
                }
            )
        except Exception as exc:  # noqa: BLE001 — keep extraction moving and record the miss
            warnings.append({"page": page_number, "message": f"An embedded image could not be saved ({exc})."})
    return saved


def _tables(page: pymupdf.Page, page_number: int, warnings: list[dict]) -> list[dict]:
    # A biology figure can be tens of thousands of drawn paths. Searching that for a table
    # holds the API for nearly a minute and the status check then times out.
    if _content_weight(page) > 180_000:
        return []
    finder = getattr(page, "find_tables", None)
    if finder is None:
        return []
    try:
        found = finder()
    except Exception as exc:  # noqa: BLE001
        warnings.append({"page": page_number, "message": f"Table detection failed ({exc})."})
        return []
    tables: list[dict] = []
    for table in getattr(found, "tables", []) or []:
        try:
            rows = table.extract() or []
        except Exception:
            continue
        cleaned = [[squash(cell or "") for cell in row] for row in rows if any(cell for cell in row)]
        if len(cleaned) < 2 or max((len(row) for row in cleaned), default=0) < 2:
            continue
        tables.append({"rows": cleaned[:40]})
    return tables


def _content_weight(page: pymupdf.Page) -> int:
    document = page.parent
    total = 0
    for xref in page.get_contents():
        total += len(document.xref_stream_raw(xref) or b"")
        if total > 180_000:
            return total
    return total


def _ocr_page(page: pymupdf.Page, page_number: int, image_dir: Path) -> str:
    if shutil.which("tesseract") is None:
        return ""
    image = image_dir / f"ocr-page-{page_number}.png"
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6), alpha=False)
    pixmap.save(image)
    try:
        completed = subprocess.run(
            ["tesseract", str(image), "stdout", "--psm", "6"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return squash(completed.stdout or "")


def load_extracted(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
