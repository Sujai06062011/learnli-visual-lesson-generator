"""Static checks, and browser checks when Playwright can launch Chromium."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

from schemas.models import CheckResult, LessonContent, ScienceReview, TestReport, VisualSequences

# A label's estimated box is not a reason to redraw the picture.
_SOFT_SVG_CHECKS = ("text inside canvas", "text overlap")
# The picture step already kept the file. These do not fail the finished lesson.
_KEPT_CHECKS = _SOFT_SVG_CHECKS + (
    "viewBox",
    "dimensions",
    "unique ids",
    "animation targets",
    "distinct visuals",
    "source references",
)


class _SvgCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.bad: list[str] = []
        self.texts: list[dict] = []
        self.viewboxes: list[str] = []
        self.widths: list[str] = []
        self.heights: list[str] = []
        self._capture = False
        self._current: dict | None = None
        self._origins: list[tuple[float, float]] = [(0.0, 0.0)]

    def handle_starttag(self, tag, attrs):
        attributes = {key.lower(): value for key, value in attrs}
        tag_name = tag.lower()
        if tag_name in {"script", "foreignobject"}:
            self.bad.append(tag_name)
        for key in attributes:
            if key.startswith("on"):
                self.bad.append(key)
        if "id" in attributes:
            self.ids.append(attributes["id"])
        dx, dy = _translate(attributes.get("transform", ""))
        ox, oy = self._origins[-1]
        if tag_name in {"g", "svg", "a"}:
            self._origins.append((ox + dx, oy + dy))
        if tag_name == "svg":
            if "viewbox" in attributes:
                self.viewboxes.append(attributes["viewbox"])
            if "width" in attributes:
                self.widths.append(attributes["width"])
            if "height" in attributes:
                self.heights.append(attributes["height"])
        if tag_name == "text":
            has_xy = "x" in attributes or "y" in attributes
            self._capture = True
            self._current = {
                "x": (_num(attributes["x"]) if "x" in attributes else 0) + ox + dx,
                "y": (_num(attributes["y"]) if "y" in attributes else 0) + oy + dy,
                "size": _font_size(attributes),
                "anchor": attributes.get("text-anchor", "start"),
                "text": "",
                "positioned": has_xy or (ox, oy) != (0.0, 0.0) or bool(attributes.get("transform")),
            }
        if tag_name == "tspan" and self._current is not None:
            if "x" in attributes:
                self._current["x"] = _num(attributes["x"]) + ox
                self._current["positioned"] = True
            if "y" in attributes:
                self._current["y"] = _num(attributes["y"]) + oy
                self._current["positioned"] = True

    def handle_data(self, data):
        if self._capture and self._current is not None:
            self._current["text"] += data

    def handle_endtag(self, tag):
        tag_name = tag.lower()
        if tag_name in {"g", "svg", "a"} and len(self._origins) > 1:
            self._origins.pop()
        if tag_name == "text" and self._current is not None:
            self.texts.append(self._current)
            self._current = None
            self._capture = False


def _fails_job(item: CheckResult) -> bool:
    return (not item.passed) and not any(item.name.endswith(name) for name in _KEPT_CHECKS)


def _translate(value: str) -> tuple[float, float]:
    match = re.search(r"translate\(\s*(-?\d+(?:\.\d+)?)(?:[\s,]+(-?\d+(?:\.\d+)?))?\s*\)", value or "")
    if not match:
        return 0.0, 0.0
    return float(match.group(1)), float(match.group(2) or 0)


def _font_size(attributes: dict) -> float:
    if attributes.get("font-size"):
        return _num(attributes["font-size"], 14)
    match = re.search(r"font-size\s*:\s*(\d+(?:\.\d+)?)", attributes.get("style", ""))
    return float(match.group(1)) if match else 14


def _num(value: str | None, default: float = 0) -> float:
    if not value:
        return default
    match = re.search(r"-?\d+(\.\d+)?", value)
    return float(match.group(0)) if match else default


def check_static(
    lesson: LessonContent,
    visuals: VisualSequences,
    review: ScienceReview,
    html: str,
    *,
    strict: bool = True,
) -> TestReport:
    content: list[CheckResult] = []
    substeps = [sub for step in lesson.steps for sub in step.substeps]
    if strict:
        content.append(CheckResult(name="nine substeps", passed=len(substeps) == 9, detail=str(len(substeps))))
    else:
        per_step = [len(step.substeps) for step in lesson.steps]
        bounded = 4 <= len(lesson.steps) <= 8 and all(2 <= count <= 4 for count in per_step) and len(substeps) <= 20
        content.append(CheckResult(name="bounded substeps", passed=bounded, detail=str(len(substeps))))
    content.append(
        CheckResult(
            name="required fields",
            passed=all(sub.heading and sub.description for sub in substeps) and bool(lesson.title),
        )
    )
    content.append(
        CheckResult(
            name="source references",
            passed=all(sub.source_pages or sub.printed_pages for sub in substeps),
        )
    )
    content.append(
        CheckResult(
            name="scientific review recorded",
            passed=review.status.value in {"APPROVED", "NEEDS_REVISION", "HUMAN_REVIEW_REQUIRED"},
            detail=review.status.value,
        )
    )
    serious = [issue for issue in review.issues if issue.severity.value == "high"]
    content.append(
        CheckResult(
            name="no unresolved high-severity science issue",
            passed=not (review.status.value == "APPROVED" and bool(serious)),
            detail=review.status.value,
        )
    )
    svg_checks: list[CheckResult] = []
    hashes: list[str] = []
    for group in visuals.mainSteps:
        for sequence in group:
            hashes.append(sequence.html)
            svg_checks.extend(_check_svg(sequence.id, sequence.html))
            missing = [
                animation.target
                for animation in sequence.animations
                if animation.target.startswith("#") and animation.target[1:] not in sequence.html
            ]
            svg_checks.append(
                CheckResult(
                    name=f"{sequence.id} animation targets",
                    passed=not missing,
                    detail=", ".join(missing),
                )
            )
    distinct = len(set(hashes))
    if strict:
        svg_checks.append(CheckResult(name="nine distinct visuals", passed=distinct == 9, detail=str(distinct)))
        html_checks = [
            CheckResult(name="starts with a document", passed=html.lstrip().lower().startswith("<!doctype html")),
            CheckResult(name="dictionary populated", passed="window.TOPIC_DICTIONARY = {" in html and lesson.title in html),
            CheckResult(name="visual data populated", passed="window.VISUAL_SEQUENCE_DATA = {" in html and "visual-1-1" in html),
            CheckResult(name="template runtime kept", passed='id="visual-sequence-runtime"' in html and 'id="startLearningButton"' in html),
            CheckResult(
                name="placeholders removed",
                passed="Substep 1 Heading" not in html.split("window.VISUAL_SEQUENCE_DATA", 1)[0]
                and "Equation Placeholder" not in html.split("window.VISUAL_SEQUENCE_DATA", 1)[0],
            ),
        ]
    else:
        svg_checks.append(
            CheckResult(name="distinct visuals", passed=distinct == len(substeps) and distinct > 0, detail=str(distinct))
        )
        html_checks = [
            CheckResult(name="starts with a document", passed=html.lstrip().lower().startswith("<!doctype html")),
            CheckResult(name="biology lesson populated", passed="window.BIOLOGY_LESSON = {" in html and lesson.title in html),
            CheckResult(name="biology player kept", passed='id="biology-player"' in html and 'id="chemicalIntroStart"' in html),
        ]
    failed = [item for item in content + svg_checks + html_checks if _fails_job(item)]
    return TestReport(
        topic_id=lesson.topic_id,
        status="failed" if failed else "passed",
        content=content,
        svg=svg_checks,
        html=html_checks,
    )


def _check_svg(sequence_id: str, svg: str) -> list[CheckResult]:
    parser = _SvgCollector()
    try:
        parser.feed(svg)
    except Exception as exc:  # noqa: BLE001
        return [CheckResult(name=f"{sequence_id} markup", passed=False, detail=str(exc))]
    checks = [
        CheckResult(name=f"{sequence_id} markup", passed=True),
        CheckResult(
            name=f"{sequence_id} viewBox",
            passed=any(re.sub(r"\s+", " ", box).strip() == "0 0 680 420" for box in parser.viewboxes),
            detail=", ".join(parser.viewboxes),
        ),
        CheckResult(
            name=f"{sequence_id} dimensions",
            passed=(not parser.widths or parser.widths[0] == "680") and (not parser.heights or parser.heights[0] == "420"),
        ),
        CheckResult(name=f"{sequence_id} no script", passed=not parser.bad, detail=", ".join(parser.bad)),
        CheckResult(
            name=f"{sequence_id} unique ids",
            passed=len(parser.ids) == len(set(parser.ids)),
            detail=", ".join(sorted({item for item in parser.ids if parser.ids.count(item) > 1})),
        ),
    ]
    boxes = [_text_box(item) if item.get("positioned") else None for item in parser.texts]
    outside = [
        item["text"][:40]
        for item, box in zip(parser.texts, boxes)
        if box and (box[0] < -2 or box[1] < -2 or box[2] > 682 or box[3] > 422)
    ]
    checks.append(CheckResult(name=f"{sequence_id} text inside canvas", passed=not outside, detail="; ".join(outside[:4])))
    overlaps: list[str] = []
    for index, first in enumerate(boxes):
        if not first:
            continue
        for second in boxes[index + 1 :]:
            if second and _overlap_ratio(first, second) > 0.45:
                overlaps.append("text overlap")
                break
    checks.append(CheckResult(name=f"{sequence_id} text overlap", passed=not overlaps, detail=str(len(overlaps))))
    return checks


def _text_box(item: dict) -> tuple[float, float, float, float] | None:
    text = item["text"].strip()
    if not text:
        return None
    width = len(text) * item["size"] * 0.52
    height = item["size"]
    x = item["x"]
    if item["anchor"] == "middle":
        x -= width / 2
    elif item["anchor"] == "end":
        x -= width
    y = item["y"] - height * 0.82
    return (x, y, x + width, y + height)


def _overlap_ratio(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> float:
    ix = max(0, min(first[2], second[2]) - max(first[0], second[0]))
    iy = max(0, min(first[3], second[3]) - max(first[1], second[1]))
    area = ix * iy
    if area <= 0:
        return 0
    first_area = max(1, (first[2] - first[0]) * (first[3] - first[1]))
    second_area = max(1, (second[2] - second[0]) * (second[3] - second[1]))
    return area / min(first_area, second_area)


def run_browser(html_path: Path, screenshot_dir: Path, browser) -> dict:
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    console: list[str] = []
    failed: list[str] = []
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.on("console", lambda message: console.append(message.text) if message.type == "error" else None)
    page.on("requestfailed", lambda request: failed.append(request.url) if "favicon" not in request.url else None)
    shots: list[str] = []
    try:
        page.goto(html_path.resolve().as_uri(), wait_until="domcontentloaded", timeout=30000)
        page.click("#startLearningButton", timeout=8000)
        page.wait_for_selector("#sequenceMount svg", timeout=8000)
        visited = 0
        for main in range(3):
            page.locator(".topic-stepper-item").nth(main).locator("button").click()
            page.wait_for_selector("#sequenceMount svg")
            for sub in range(3):
                if sub:
                    page.click("#visualNext")
                page.wait_for_selector("#sequenceMount svg")
                indicator = page.locator(".step-indicator").inner_text().strip()
                expected = f"{main + 1}.{sub + 1}"
                if indicator != expected:
                    raise RuntimeError(f"Expected substep {expected}, saw {indicator}.")
                heading = page.locator("#visualCurrentHeading").inner_text().strip()
                if not heading:
                    raise RuntimeError(f"Missing heading at {expected}.")
                explanation = page.locator("#explanationStage").inner_text().strip()
                if len(explanation) < 20:
                    raise RuntimeError(f"Explanation panel empty at {expected}.")
                shot = screenshot_dir / f"substep-{expected}.png"
                page.locator("#visualStage").screenshot(path=str(shot))
                shots.append(str(shot.name))
                visited += 1
        page.click("#equationToggle")
        equation = page.locator(".equation-title").inner_text().strip()
        if not equation:
            raise RuntimeError("Equation panel did not show a heading.")
        page.click("#visualReset")
        ignored = [item for item in console if "favicon" in item.lower()]
        errors = [item for item in console if item not in ignored]
        return {
            "status": "failed" if errors else "passed",
            "reason": errors[0] if errors else "",
            "console_errors": errors,
            "failed_requests": failed,
            "steps_visited": visited,
            "screenshots": shots,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "failed",
            "reason": str(exc),
            "console_errors": console,
            "failed_requests": failed,
            "steps_visited": len(shots),
            "screenshots": shots,
        }
    finally:
        page.close()


def save_report(report: TestReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")


def load_report(path: Path) -> TestReport:
    return TestReport.model_validate(json.loads(path.read_text(encoding="utf-8")))
