"""Run the chapter pipeline and record progress from finished work."""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from config import settings
from database import repository
from pipeline import (
    chapter_analyser,
    content_generator,
    html_integrator,
    package_builder,
    pdf_extractor,
    quality_checker,
    science_reviewer,
    storyboard_generator,
    svg_generator,
)
from schemas.models import ReviewStatus, TestReport
from services.openai_client import bind_job, require_api_key
from services.progress_manager import combined_stage_status, refresh

logger = logging.getLogger("learnli.pipeline")

TOPIC_ORDER = ["content", "storyboard", "review", "svg", "html", "technical", "browser"]


class PipelineCancelled(RuntimeError):
    pass


def run_job(
    job_id: str,
    cancel: threading.Event,
    resume_stage: str | None = None,
    topic_ids: list[str] | None = None,
    replace: bool = False,
) -> None:
    job = repository.get_job(job_id)
    if job is None:
        return
    workspace = Path(job["workspace"])
    _prepare(workspace)
    try:
        require_api_key()
        bind_job(job_id, workspace)
        repository.update_job(job_id, status="running", started_at=job["started_at"] or repository.utc_now(), error=None)
        analysis_path = workspace / "analysis" / "chapter_analysis.json"
        if topic_ids is None:
            if analysis_path.exists() and repository.list_topics(job_id):
                repository.update_job(job_id, status="ready", finished_at=repository.utc_now(), current_topic=None, error=None)
                repository.add_event(job_id, "Topics are already identified. Choose which ones to run.", stage_id="topics")
                refresh(job_id)
                return
            _chapter_stages(job_id, workspace, cancel)
            repository.update_job(
                job_id,
                status="ready",
                finished_at=repository.utc_now(),
                current_topic=None,
                error=None,
            )
            repository.add_event(job_id, "Topics are ready. Choose one topic or run all of them.", stage_id="topics")
            refresh(job_id)
            return
        if not analysis_path.exists():
            raise RuntimeError("The chapter has not been analysed yet.")
        analysis = chapter_analyser.load_analysis(analysis_path)
        selected = [topic for topic in analysis.topics if topic.id in set(topic_ids)]
        if not selected:
            raise RuntimeError("Select at least one topic from the list.")
        browser = _browser()
        try:
            for topic in selected:
                _check_cancel(cancel)
                lesson_path = workspace / "html" / topic.id / "lesson.html"
                if lesson_path.exists() and not replace:
                    repository.update_topic(job_id, topic.id, status="completed", detail="Lesson files are ready")
                    repository.add_event(job_id, f"{topic.title} is already generated.", stage_id="topics", topic_id=topic.id)
                    continue
                if replace:
                    _clear_topic(workspace, topic.id)
                repository.update_job(job_id, current_topic=topic.title)
                repository.update_topic(job_id, topic.id, status="in_progress", detail="Starting")
                _topic(job_id, workspace, analysis, topic, browser, cancel, resume_stage if len(selected) == 1 else None)
                repository.update_topic(job_id, topic.id, status="completed", detail="Lesson files are ready")
        finally:
            if browser is not None:
                browser["browser"].close()
                browser["playwright"].stop()
        _sync_topic_stages(job_id)
        _check_cancel(cancel)
        _mark("package", job_id, "in_progress", "Building the chapter ZIP", 0.4)
        archive = package_builder.assemble(workspace, analysis, job["grade"], job["subject"])
        _mark("package", job_id, "completed", f"ZIP ready ({archive.name})", 1)
        warnings = _collect_warnings(workspace, analysis)
        remaining = [
            topic.title
            for topic in analysis.topics
            if not (workspace / "html" / topic.id / "lesson.html").exists()
        ]
        if remaining:
            status = "ready"
            repository.add_event(
                job_id,
                f"Generated the selected topics. Still available: {', '.join(remaining)}.",
                stage_id="package",
            )
        else:
            status = "completed_with_warnings" if warnings else "completed"
            repository.add_event(job_id, "Chapter package is ready to download.", stage_id="package")
        repository.update_job(
            job_id,
            status=status,
            warnings=warnings,
            finished_at=repository.utc_now(),
            current_topic=None,
            generation_mode=settings.generation_mode,
        )
        refresh(job_id)
    except PipelineCancelled:
        repository.update_job(job_id, status="cancelled", finished_at=repository.utc_now(), error="Cancelled by the team.")
        repository.add_event(job_id, "Generation cancelled.", level="warning")
        refresh(job_id)
    except Exception as exc:
        logger.exception("Job %s failed", job_id)
        _fail_open_topic(job_id, str(exc))
        repository.update_job(job_id, status="failed", error=str(exc), finished_at=repository.utc_now())
        repository.add_event(job_id, str(exc), level="error")
        refresh(job_id)
    finally:
        _archive(job_id)
        _remember_finish(job_id)


def _fail_open_topic(job_id: str, message: str) -> None:
    detail = message[:240]
    for topic in repository.list_topics(job_id):
        if topic["status"] != "in_progress":
            continue
        repository.update_topic(job_id, topic["topic_id"], status="failed", detail=detail)
        for row in topic.get("stages") or []:
            if row["status"] == "in_progress":
                repository.set_topic_stage(job_id, topic["topic_id"], row["stage_id"], "failed", detail)
                repository.set_stage(job_id, row["stage_id"], "failed", detail)


def _remember_finish(job_id: str) -> None:
    try:
        from services.accounts import finish_run

        job = repository.get_job(job_id) or {}
        finish_run(job_id, str(job.get("status") or ""))
    except Exception:
        logger.warning("Could not close the account record for %s", job_id, exc_info=True)


def _archive(job_id: str) -> None:
    try:
        from services.archive import sync_job

        sync_job(job_id)
    except Exception:
        logger.warning("Could not copy job %s to Supabase", job_id, exc_info=True)


def _chapter_stages(job_id: str, workspace: Path, cancel: threading.Event) -> None:
    job = repository.get_job(job_id)
    _check_cancel(cancel)
    pdf_path = workspace / "input" / "chapter.pdf"
    _mark("extract", job_id, "in_progress", "Reading pages", 0.02)

    def on_page(done: int, total: int) -> None:
        _mark("extract", job_id, "in_progress", f"Extracted page {done} of {total}", done / max(total, 1))
        if done == 1 or done == total or done % 5 == 0:
            repository.add_event(job_id, f"Extracted page {done} of {total}.", stage_id="extract")

    extracted = pdf_extractor.extract(pdf_path, workspace / "extracted", on_page=on_page)
    _mark("extract", job_id, "completed", f"{extracted['page_count']} pages extracted", 1)
    _check_cancel(cancel)
    _mark("analyse", job_id, "in_progress", "Asking OpenAI for the chapter analysis", 0.3)
    analysis = chapter_analyser.analyse(
        extracted,
        job["grade"],
        job["subject"],
        workspace / "analysis" / "chapter_analysis.json",
    )
    limited = analysis
    if len(analysis.topics) > settings.max_topics:
        omitted = [topic.title for topic in analysis.topics[settings.max_topics :]]
        limited = analysis.model_copy(
            update={
                "topics": analysis.topics[: settings.max_topics],
                "omitted_headings": omitted,
                "warnings": analysis.warnings
                + [f"Stopped after {settings.max_topics} topics. Remaining headings are listed and were not generated."],
            }
        )
        (workspace / "analysis" / "chapter_analysis.json").write_text(limited.model_dump_json(indent=2), encoding="utf-8")
        analysis = limited
    _mark("analyse", job_id, "completed", analysis.chapter_title, 1)
    _mark("topics", job_id, "in_progress", "Reading topics from the OpenAI chapter analysis", 0.5)
    repository.replace_topics(job_id, [{"id": topic.id, "title": topic.title} for topic in analysis.topics])
    for topic in analysis.topics:
        repository.add_event(job_id, f"OpenAI identified topic: {topic.title}", stage_id="topics")
    _mark("topics", job_id, "completed", f"{len(analysis.topics)} topics from the OpenAI analysis", 1)
    chosen = job.get("chapter_name") or analysis.chapter_title
    analysis = analysis.model_copy(update={"chapter_title": chosen, "chapter_number": job.get("chapter_number") or analysis.chapter_number})
    (workspace / "analysis" / "chapter_analysis.json").write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    repository.update_job(
        job_id,
        detected_chapter_name=extracted.get("chapter_title") or analysis.chapter_title,
        chapter_name=chosen,
        chapter_number=analysis.chapter_number,
    )


def _clear_topic(workspace: Path, topic_id: str) -> None:
    for path in (
        workspace / "content" / f"{topic_id}.json",
        workspace / "storyboards" / f"{topic_id}.json",
        workspace / "reviews" / f"{topic_id}.json",
        workspace / "svg" / f"{topic_id}.json",
        workspace / "reports" / f"{topic_id}.json",
    ):
        path.unlink(missing_ok=True)
    for folder in (
        workspace / "html" / topic_id,
        workspace / "svg" / "frames" / topic_id,
        workspace / "screenshots" / topic_id,
    ):
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)


def _restore_topic(job_id: str, topic) -> None:
    for stage in TOPIC_ORDER:
        repository.set_topic_stage(job_id, topic.id, stage, "completed", "Kept from the earlier run")
    repository.update_topic(job_id, topic.id, status="completed", detail="Kept from the earlier run")


def _sync_topic_stages(job_id: str) -> None:
    topics = repository.list_topics(job_id)
    for stage in TOPIC_ORDER:
        statuses = []
        for topic in topics:
            match = next((row for row in topic["stages"] if row["stage_id"] == stage), None)
            statuses.append(match["status"] if match else "pending")
        parent = combined_stage_status(statuses)
        if parent != "pending":
            repository.set_stage(job_id, stage, parent, "Finished for the topics that have run", fraction=1)
    refresh(job_id)


def _topic(job_id, workspace, analysis, topic, browser, cancel, resume_stage) -> None:
    start_at = TOPIC_ORDER.index(resume_stage) if resume_stage in TOPIC_ORDER else 0
    content_path = workspace / "content" / f"{topic.id}.json"
    story_path = workspace / "storyboards" / f"{topic.id}.json"
    review_path = workspace / "reviews" / f"{topic.id}.json"
    svg_path = workspace / "svg" / f"{topic.id}.json"
    html_path = workspace / "html" / topic.id / "lesson.html"
    report_path = workspace / "reports" / f"{topic.id}.json"

    def needed(stage: str) -> bool:
        return TOPIC_ORDER.index(stage) >= start_at

    strict = _uses_strict_layout(job_id)
    lesson = content_generator.load_lesson(content_path) if content_path.exists() and not needed("content") else None
    story = storyboard_generator.load_storyboard(story_path) if story_path.exists() and not needed("storyboard") else None
    report = science_reviewer.load_review(review_path) if review_path.exists() and not needed("review") else None
    visuals = svg_generator.load_visuals(svg_path) if svg_path.exists() and not needed("svg") else None

    if lesson is None:
        _topic_stage(job_id, topic, "content", "in_progress", "Asking OpenAI for the lesson")
        lesson = content_generator.generate(topic, analysis, strict=strict)
        content_generator.save_lesson(lesson, content_path)
        _topic_stage(job_id, topic, "content", "completed", lesson.title)
    else:
        _topic_stage(job_id, topic, "content", "completed", "Using the saved lesson")
    _check_cancel(cancel)
    if story is None:
        _topic_stage(job_id, topic, "storyboard", "in_progress", "Asking OpenAI for the scenes" if not strict else "Asking OpenAI for the nine scenes")
        story = storyboard_generator.generate(topic, lesson, strict=strict)
        storyboard_generator.save_storyboard(story, story_path)
        _topic_stage(job_id, topic, "storyboard", "completed", "Scenes planned" if not strict else "Nine scenes planned")
    else:
        _topic_stage(job_id, topic, "storyboard", "completed", "Using the saved storyboard")
    _check_cancel(cancel)
    if report is None:
        lesson, story, report = _review_cycle(job_id, topic, lesson, story, content_path, story_path, review_path, strict)
    else:
        _topic_stage(job_id, topic, "review", _review_stage_status(report), report.status.value)
    _check_cancel(cancel)
    if visuals is None:
        def _svg_progress(done: int, total: int, substep_id: str, heading: str) -> None:
            detail = f"{substep_id} — {heading}. Completed visuals: {done}/{total}"
            _topic_stage(job_id, topic, "svg", "in_progress", detail)

        picture_count = 9 if strict else sum(len(step.substeps) for step in lesson.steps)
        _svg_progress(0, picture_count, "1.1", "Starting")
        visuals = svg_generator.generate(
            story,
            lesson.symbols,
            on_progress=_svg_progress,
            frame_dir=workspace / "svg" / "frames" / topic.id,
            lesson=lesson,
            groups=None if strict else [len(step.substeps) for step in lesson.steps],
        )
        svg_generator.save_visuals(visuals, svg_path)
        _topic_stage(job_id, topic, "svg", "completed", "Nine OpenAI visuals written" if strict else "OpenAI visuals written")
    else:
        _topic_stage(job_id, topic, "svg", "completed", "Using the saved visuals")
    _check_cancel(cancel)
    if needed("html") or not html_path.exists():
        _topic_stage(job_id, topic, "html", "in_progress", "Filling the lesson template")
        if strict:
            html_integrator.integrate(lesson, visuals, analysis, html_path)
        else:
            html_integrator.integrate_biology(lesson, visuals, analysis, html_path)
        _topic_stage(job_id, topic, "html", "completed", "lesson.html written")
    else:
        _topic_stage(job_id, topic, "html", "completed", "Using the saved lesson.html")
    html = html_path.read_text(encoding="utf-8")
    static_report = quality_checker.check_static(lesson, visuals, report, html, strict=strict)
    _topic_stage(
        job_id,
        topic,
        "technical",
        "completed" if static_report.status != "failed" else "failed",
        static_report.status,
    )
    if static_report.status == "failed":
        repository.add_event(
            job_id,
            f"{topic.title}: a technical check found a problem. The lesson was kept.",
            level="warning",
            stage_id="technical",
            topic_id=topic.id,
        )
    browser_result = _run_browser(job_id, topic, html_path, workspace / "screenshots" / topic.id, browser)
    static_report.browser_status = browser_result["status"]
    static_report.browser_reason = browser_result.get("reason") or ""
    static_report.console_errors = browser_result.get("console_errors") or []
    static_report.failed_requests = browser_result.get("failed_requests") or []
    static_report.steps_visited = browser_result.get("steps_visited") or 0
    static_report.screenshots = browser_result.get("screenshots") or []
    if browser_result["status"] == "failed":
        static_report.status = "failed"
    elif browser_result["status"] == "skipped":
        static_report.status = "passed_with_skips"
    quality_checker.save_report(static_report, report_path)
    repository.update_topic(
        job_id,
        topic.id,
        review_status=report.status.value,
        qa_status=static_report.status,
    )
    if browser_result["status"] == "failed":
        repository.add_event(
            job_id,
            f"{topic.title}: {browser_result.get('reason') or 'Browser check found a problem.'} The lesson was kept.",
            level="warning",
            stage_id="browser",
            topic_id=topic.id,
        )


def _uses_strict_layout(job_id: str) -> bool:
    job = repository.get_job(job_id) or {}
    value = job.get("strict_layout")
    # 0 is a real choice. Treating it as missing turns the switch back on.
    if value is None or value == "":
        return True
    return int(value) == 1


def _review_cycle(job_id, topic, lesson, story, content_path, story_path, review_path, strict: bool = True):
    _topic_stage(job_id, topic, "review", "in_progress", "Asking OpenAI to review the lesson")
    report = science_reviewer.review(topic, lesson, story, attempts=1)
    attempt = 1
    while report.status == ReviewStatus.needs_revision and attempt <= settings.max_review_attempts:
        lesson, story = science_reviewer.repair(topic, lesson, story, report, strict=strict)
        attempt += 1
        report = science_reviewer.review(topic, lesson, story, attempts=attempt)
    if report.status == ReviewStatus.needs_revision:
        report.status = ReviewStatus.human_review_required
        report.notes.append("Automatic correction did not clear every high-severity issue.")
    content_generator.save_lesson(lesson, content_path)
    storyboard_generator.save_storyboard(story, story_path)
    science_reviewer.save_review(report, review_path)
    _topic_stage(job_id, topic, "review", _review_stage_status(report), report.status.value)
    repository.add_event(job_id, f"{topic.title}: scientific review {report.status.value}.", stage_id="review", topic_id=topic.id)
    return lesson, story, report


def _review_stage_status(report) -> str:
    if report.status == ReviewStatus.approved:
        return "completed"
    if report.status == ReviewStatus.human_review_required:
        return "needs_revision"
    return "needs_revision"


def _run_browser(job_id, topic, html_path, screenshot_dir, browser) -> dict:
    if browser is None:
        reason = "Playwright Chromium is not available in this environment, so browser testing was skipped."
        _topic_stage(job_id, topic, "browser", "skipped", reason)
        repository.add_event(job_id, reason, level="warning", stage_id="browser", topic_id=topic.id)
        return {"status": "skipped", "reason": reason, "console_errors": [], "failed_requests": [], "steps_visited": 0, "screenshots": []}
    _topic_stage(job_id, topic, "browser", "in_progress", "Opening the lesson in a browser")
    result = quality_checker.run_browser(html_path, screenshot_dir, browser["browser"])
    status = "completed" if result["status"] == "passed" else "failed"
    _topic_stage(job_id, topic, "browser", status, result.get("reason") or "Browser checks finished")
    return result


def _browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        manager = sync_playwright().start()
        browser = manager.chromium.launch(headless=True)
    except Exception:
        logger.warning("Playwright Chromium could not launch", exc_info=True)
        return None
    return {"playwright": manager, "browser": browser}


def _topic_stage(job_id: str, topic, stage: str, status: str, detail: str) -> None:
    repository.set_topic_stage(job_id, topic.id, stage, status, detail)
    if status == "failed":
        repository.update_topic(job_id, topic.id, status="failed", detail=detail)
    elif status == "in_progress":
        repository.update_topic(job_id, topic.id, status="in_progress", detail=detail)
    else:
        repository.update_topic(job_id, topic.id, detail=detail)
    topics = repository.list_topics(job_id)
    statuses = []
    for item in topics:
        match = next((row for row in item["stages"] if row["stage_id"] == stage), None)
        statuses.append(match["status"] if match else "pending")
    parent = combined_stage_status(statuses)
    repository.set_stage(job_id, stage, parent, detail)
    repository.update_job(job_id, current_stage=stage, current_topic=topic.title)
    refresh(job_id)


def _mark(stage: str, job_id: str, status: str, detail: str, fraction: float) -> None:
    repository.set_stage(job_id, stage, status, detail, fraction=fraction)
    repository.update_job(job_id, current_stage=stage)
    refresh(job_id)


def _check_cancel(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise PipelineCancelled()


def _prepare(workspace: Path) -> None:
    for name in ("input", "extracted", "analysis", "content", "storyboards", "reviews", "svg", "html", "screenshots", "reports"):
        (workspace / name).mkdir(parents=True, exist_ok=True)


def _collect_warnings(workspace: Path, analysis) -> list[dict]:
    warnings = [{"message": item, "severity": "low"} for item in analysis.warnings if item]
    skipped_browser = False
    for topic in analysis.topics:
        path = workspace / "reviews" / f"{topic.id}.json"
        if not path.exists():
            continue
        report = science_reviewer.load_review(path)
        if report.status != ReviewStatus.approved:
            warnings.append(
                {
                    "message": f"{topic.title}: scientific review is {report.status.value}.",
                    "severity": "medium",
                }
            )
        for issue in report.issues:
            if issue.severity.value != "low":
                warnings.append({"message": f"{topic.title}: {issue.description}", "severity": issue.severity.value})
        qa_path = workspace / "reports" / f"{topic.id}.json"
        if qa_path.exists():
            qa = quality_checker.load_report(qa_path)
            if qa.browser_status == "skipped":
                skipped_browser = True
    if skipped_browser:
        warnings.append(
            {
                "message": "Browser testing was skipped because Chromium is not available on this server.",
                "severity": "low",
            }
        )
    return warnings[:40]
