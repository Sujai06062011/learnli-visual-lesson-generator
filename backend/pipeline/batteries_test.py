"""Run the visual pipeline for NCERT section 2.6 only.

Nothing in this module starts by itself. The test route calls launch().
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from pathlib import Path

from config import ROOT, settings
from pipeline import content_generator, html_integrator, pdf_extractor, quality_checker, science_reviewer, storyboard_generator, svg_generator
from pipeline.pdf_extractor import PdfRejected
from pipeline.section_slice import slice_section
from schemas.models import ChapterAnalysis, ReviewStatus, TopicOutline
from services.openai_client import bind_job, bind_reasoning_effort, require_api_key

_STAGES = [
    ("extract", "Source extraction"),
    ("content", "Lesson content generation"),
    ("storyboard", "Storyboard generation"),
    ("svg", "SVG generation"),
    ("review", "Scientific review"),
    ("html", "HTML integration"),
    ("validation", "Final validation"),
]

_LESSON_GUIDANCE = """This run is only section 2.6 Batteries. Do not use electrolytic cells, fuel cells, or exercise questions.

Validate this proposed sequence against the teaching text before you write. Use a proposed point only when the extract supports it. If it does not, replace that point with one the extract does support and say so in teacher_explanation.

Main step 1, Primary batteries: what a primary battery is; dry-cell construction and working; mercury-cell construction and working.
Main step 2, Secondary batteries: what a rechargeable battery is; lead storage battery construction and discharge; charging and discharging, including the nickel-cadmium cell only to the depth the extract gives.
Main step 3, Comparing battery operation: primary versus secondary; electron and ion movement during operation; whether the electrode reactions reverse on charging.

The dry cell in this section is a zinc container anode, a central carbon rod, a manganese dioxide and carbon mixture, and a moist ammonium chloride and zinc chloride paste. The mercury cell uses a zinc-mercury amalgam, mercury(II) oxide with carbon, and a paste of potassium hydroxide and zinc oxide. The lead storage battery uses lead, lead dioxide, and sulphuric acid. Do not add a battery the extract does not describe."""

_STORY_GUIDANCE = """Write nine different scenes for this Batteries lesson only.

Do not draw a generic two-beaker zinc-copper cell, and do not draw a zinc-lead cell in place of a dry cell.
When the substep is the dry cell, the scene uses the zinc container anode, the central carbon rod, the manganese dioxide and carbon mixture, the moist ammonium chloride and zinc chloride paste, electron flow in the external circuit, and the electrode reactions from the lesson.
When the substep is the mercury cell, show the zinc-mercury amalgam anode, the mercury(II) oxide and carbon cathode mixture, and the potassium hydroxide and zinc oxide paste.
When the substep is the lead storage battery, show the lead anode, the lead dioxide cathode, sulphuric acid, lead sulphate forming on discharge, and the reverse change on charging.
For the nickel-cadmium cell, show only the construction and reaction the lesson took from the extract.
Each scene needs its own objects and its own movement."""

_lock = threading.Lock()
_status_lock = threading.Lock()
_running = False
_clock = {"job_id": "", "mark": 0.0}


class BatteriesBusy(RuntimeError):
    pass


def output_root() -> Path:
    return ROOT / "test-output" / "batteries"


def sample_pdf() -> Path:
    path = ROOT / "sample-input" / "lech102.pdf"
    if not path.exists():
        raise FileNotFoundError("sample-input/lech102.pdf is not in the project.")
    return path


def launch(pdf_bytes: bytes | None, filename: str | None = None) -> dict:
    """Start one Batteries run and return without waiting for OpenAI."""
    require_api_key()
    if pdf_bytes is not None and not pdf_bytes.startswith(b"%PDF-"):
        raise PdfRejected("The file is not a PDF.")
    if pdf_bytes is None:
        sample_pdf()
    global _running
    with _lock:
        if _running:
            raise BatteriesBusy("A Batteries test is already running.")
        _running = True
    job_id = "bat_" + secrets.token_hex(8)
    output = output_root() / job_id
    try:
        output.mkdir(parents=True, exist_ok=True)
        if pdf_bytes:
            pdf_path = output / "source.pdf"
            pdf_path.write_bytes(pdf_bytes)
            source_label = filename or "upload.pdf"
        else:
            pdf_path = sample_pdf()
            source_label = "sample-input/lech102.pdf"
        _write(output, _status(job_id, "running", "extract", 0, source_label))
        thread = threading.Thread(
            target=_execute,
            args=(job_id, pdf_path, output, source_label),
            name=f"batteries-{job_id}",
            daemon=True,
        )
        thread.start()
    except Exception:
        _release()
        raise
    return {
        "job_id": job_id,
        "status": "running",
        "status_url": f"/api/test/generate-batteries/{job_id}",
        "output_dir": f"test-output/batteries/{job_id}",
        "source": source_label,
    }


def read_status(job_id: str) -> dict | None:
    path = output_root() / job_id / "status.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _execute(job_id: str, pdf_path: Path, output: Path, source_label: str) -> None:
    stop = threading.Event()
    ticker = threading.Thread(target=_tick, args=(output, job_id, stop), name=f"batteries-tick-{job_id}", daemon=True)
    ticker.start()
    try:
        bind_job(job_id, output)
        # High reasoning on gpt-6.2-astra held the storyboard open until the client gave up.
        bind_reasoning_effort("low")
        _mark(output, job_id, "running", "extract", source_label)
        extracted = pdf_extractor.extract(pdf_path, output / "extracted")
        section = slice_section(extracted, "2.6")
        (output / "source-extraction.json").write_text(json.dumps(section, indent=2), encoding="utf-8")
        topic, analysis = _models(section, extracted)
        _mark(output, job_id, "running", "content", source_label)
        lesson = content_generator.generate(topic, analysis, guidance=_LESSON_GUIDANCE)
        content_generator.save_lesson(lesson, output / "lesson-content.json")
        _mark(output, job_id, "running", "storyboard", source_label)
        story = storyboard_generator.generate(topic, lesson, guidance=_STORY_GUIDANCE)
        storyboard_generator.save_storyboard(story, output / "storyboard.json")
        _mark(output, job_id, "running", "svg", source_label, completed_visuals=0, substep="1.1")
        visuals = _draw(output, job_id, story, lesson, source_label)
        _mark(output, job_id, "running", "review", source_label, completed_visuals=9)
        report = _review_and_repair(output, job_id, topic, lesson, story, visuals, source_label)
        lesson = content_generator.load_lesson(output / "lesson-content.json")
        story = storyboard_generator.load_storyboard(output / "storyboard.json")
        visuals = svg_generator.load_visuals(output / "visual-sequences.json")
        _mark(output, job_id, "running", "html", source_label, completed_visuals=9)
        html = html_integrator.integrate(lesson, visuals, analysis, output / "lesson.html")
        _mark(output, job_id, "running", "validation", source_label, completed_visuals=9)
        validation = _validate(output, lesson, visuals, report, html)
        _write_log(output, job_id, validation)
        if validation["status"] == "failed" or validation["browser_status"] == "failed":
            final = "failed"
        elif validation["browser_status"] != "passed":
            final = "completed_with_skips"
        else:
            final = "completed"
        _mark(output, job_id, final, "validation", source_label, completed_visuals=9, validation=validation)
    except Exception as exc:
        current = read_status(job_id) or _status(job_id, "failed", "extract", 0, source_label)
        current["status"] = "failed"
        current["error"] = str(exc)[:800]
        current["activity"] = "Stopped."
        for stage in current.get("stages") or []:
            if stage.get("status") == "in_progress":
                stage["status"] = "failed"
        _write(output, current)
    finally:
        stop.set()
        _release()


def _draw(output: Path, job_id: str, story, lesson, source_label):
    state = {"last": "1.1"}

    def on_progress(done: int, total: int, substep_id: str, heading: str) -> None:
        state["last"] = f"{substep_id} — {heading}"
        _mark(
            output,
            job_id,
            "running",
            "svg",
            source_label,
            completed_visuals=done,
            visual_total=total,
            substep=state["last"],
        )

    visuals = svg_generator.generate(
        story,
        lesson.symbols,
        on_progress=on_progress,
        frame_dir=output / "svg",
        lesson=lesson,
    )
    svg_generator.save_visuals(visuals, output / "visual-sequences.json")
    return visuals


def _review_and_repair(output, job_id, topic, lesson, story, visuals, source_label):
    report = science_reviewer.review(topic, lesson, story, attempts=1, visual_notes=_visual_notes(visuals))
    attempt = 1
    while report.status == ReviewStatus.needs_revision and attempt <= settings.max_review_attempts:
        lesson, story = science_reviewer.repair(topic, lesson, story, report)
        content_generator.save_lesson(lesson, output / "lesson-content.json")
        storyboard_generator.save_storyboard(story, output / "storyboard.json")
        _mark(output, job_id, "running", "svg", source_label, completed_visuals=0, substep="Regenerating visuals after review")
        visuals = _draw(output, job_id, story, lesson, source_label)
        attempt += 1
        _mark(output, job_id, "running", "review", source_label, completed_visuals=9)
        report = science_reviewer.review(topic, lesson, story, attempts=attempt, visual_notes=_visual_notes(visuals))
    if report.status == ReviewStatus.needs_revision:
        report.status = ReviewStatus.human_review_required
        report.notes.append("Automatic correction did not clear every scientific issue.")
    science_reviewer.save_review(report, output / "science-review.json")
    return report


def _visual_notes(visuals) -> str:
    parts: list[str] = []
    for group in visuals.mainSteps:
        for sequence in group:
            labels = sequence.html[:1500]
            motions = [item.target for item in sequence.animations]
            parts.append(f"{sequence.id} motions={motions}\n{labels}")
    return "\n\n".join(parts)


def _validate(output: Path, lesson, visuals, report, html: str) -> dict:
    static_report = quality_checker.check_static(lesson, visuals, report, html)
    browser = _browser_check(output / "lesson.html", output / "screenshots")
    static_report.browser_status = browser["status"] if browser["status"] in {"passed", "failed", "skipped"} else "skipped"
    static_report.browser_reason = browser.get("reason") or ""
    static_report.console_errors = browser.get("console_errors") or []
    static_report.screenshots = browser.get("screenshots") or []
    if browser["status"] == "failed":
        static_report.status = "failed"
    elif browser["status"] == "skipped" and static_report.status == "passed":
        static_report.status = "passed_with_skips"
    quality_checker.save_report(static_report, output / "validation.json")
    return {
        "status": static_report.status,
        "browser_status": static_report.browser_status,
        "browser_reason": static_report.browser_reason,
        "screenshots": static_report.screenshots,
    }


def _browser_check(html_path: Path, screenshot_dir: Path) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status": "skipped", "reason": "Playwright is not installed.", "screenshots": [], "console_errors": []}
    try:
        manager = sync_playwright().start()
        browser = manager.chromium.launch(headless=True)
    except Exception as exc:
        return {"status": "skipped", "reason": f"Playwright Chromium did not launch ({exc}).", "screenshots": [], "console_errors": []}
    try:
        return quality_checker.run_browser(html_path, screenshot_dir, browser)
    finally:
        browser.close()
        manager.stop()


def _models(section: dict, extracted: dict) -> tuple[TopicOutline, ChapterAnalysis]:
    teaching = [item["text"] for item in section["teaching"]]
    topic = TopicOutline(
        id="batteries",
        title=section["title"] or "2.6 Batteries",
        subtopics=[item for item in section["headings"][1:] if item],
        pages=section["pdf_pages"],
        printed_pages=section["printed_pages"],
        source_paragraphs=teaching[:16],
        key_concepts=[item for item in section["headings"] if item != section["title"]],
    )
    analysis = ChapterAnalysis(
        chapter_title=extracted.get("chapter_title") or "Electrochemistry",
        chapter_number=extracted.get("chapter_number") or 2,
        grade="12",
        subject="Chemistry",
        sections=[section["title"] or "2.6 Batteries"],
        topics=[topic],
        generation_mode="openai",
    )
    return topic, analysis


def _write_log(output: Path, job_id: str, validation: dict) -> None:
    calls = []
    raw = output / "openai-calls.jsonl"
    if raw.exists():
        for line in raw.read_text(encoding="utf-8").splitlines():
            if line.strip():
                calls.append(json.loads(line))
    payload = {"job_id": job_id, "calls": calls, "validation": validation}
    (output / "generation-log.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _status(job_id: str, status: str, current: str, completed_visuals: int, source: str, **extra) -> dict:
    rows = []
    current_index = [item[0] for item in _STAGES].index(current) if current in {item[0] for item in _STAGES} else 0
    for index, (stage_id, name) in enumerate(_STAGES):
        if status == "failed" and stage_id == current:
            stage_status = "failed"
        elif index < current_index or (status.startswith("completed") and index <= current_index):
            stage_status = "completed"
        elif stage_id == current and status == "running":
            stage_status = "in_progress"
        else:
            stage_status = "pending"
        rows.append({"id": stage_id, "name": name, "status": stage_status})
    body = {
        "job_id": job_id,
        "status": status,
        "source": source,
        "output_dir": f"test-output/batteries/{job_id}",
        "stages": rows,
        "completed_visuals": completed_visuals,
        "visual_total": extra.get("visual_total", 9),
        "current_substep": extra.get("substep", ""),
        "error": extra.get("error"),
        "validation": extra.get("validation"),
    }
    return body


def _mark(output: Path, job_id: str, status: str, stage: str, source: str, completed_visuals: int = 0, **extra) -> None:
    _clock["job_id"] = job_id
    _clock["mark"] = time.time()
    body = _status(job_id, status, stage, completed_visuals, source, **extra)
    body["elapsed_seconds"] = 0
    body["activity"] = "Waiting for the OpenAI response." if status == "running" else ""
    _write(output, body)


def _tick(output: Path, job_id: str, stop: threading.Event) -> None:
    while not stop.wait(5):
        with _status_lock:
            body = read_status(job_id)
            if not body or body.get("status") != "running" or _clock["job_id"] != job_id:
                continue
            elapsed = max(0, int(time.time() - _clock["mark"]))
            body["elapsed_seconds"] = elapsed
            body["activity"] = f"Waiting for the OpenAI response. {elapsed}s on this stage."
            _write_file(output, body)


def _write(output: Path, body: dict) -> None:
    with _status_lock:
        _write_file(output, body)


def _write_file(output: Path, body: dict) -> None:
    output.mkdir(parents=True, exist_ok=True)
    target = output / "status.json"
    temporary = output / "status.json.tmp"
    temporary.write_text(json.dumps(body, indent=2), encoding="utf-8")
    temporary.replace(target)


def _release() -> None:
    global _running
    with _lock:
        _running = False
