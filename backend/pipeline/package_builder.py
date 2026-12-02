"""Build the chapter folder and ZIP the team downloads."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from schemas.models import ChapterAnalysis
from services.textutil import safe_name


def chapter_folder_name(analysis: ChapterAnalysis) -> str:
    title = safe_name(analysis.chapter_title, "Chapter")
    if analysis.chapter_number:
        title = re_strip_number(title)
        return safe_name(f"Chapter {analysis.chapter_number:02d} - {title}")
    return title


def re_strip_number(title: str) -> str:
    import re

    return re.sub(r"^(chapter|unit)\s+\d+\s*[-:]*\s*", "", title, flags=re.I).strip() or title


def assemble(workspace: Path, analysis: ChapterAnalysis, grade: str, subject: str) -> Path:
    root = workspace / "package" / "LearnLI Visual Learning" / safe_name(f"Grade {grade}") / safe_name(subject) / chapter_folder_name(analysis)
    if root.exists():
        shutil.rmtree(root)
    visual_root = root / "Visual Learning"
    visual_root.mkdir(parents=True)
    analysis_path = workspace / "analysis" / "chapter_analysis.json"
    if analysis_path.exists():
        shutil.copy(analysis_path, root / "chapter-analysis.json")
    (root / "README.md").write_text(_readme(analysis, grade, subject), encoding="utf-8")
    for topic in analysis.topics:
        topic_dir = visual_root / safe_name(topic.title)
        topic_dir.mkdir(parents=True, exist_ok=True)
        mapping = {
            workspace / "content" / f"{topic.id}.json": topic_dir / "content.json",
            workspace / "storyboards" / f"{topic.id}.json": topic_dir / "storyboard.json",
            workspace / "svg" / f"{topic.id}.json": topic_dir / "visual-sequences.json",
            workspace / "reviews" / f"{topic.id}.json": topic_dir / "science-review.json",
            workspace / "reports" / f"{topic.id}.json": topic_dir / "test-report.json",
            workspace / "html" / topic.id / "lesson.html": topic_dir / "lesson.html",
        }
        for source, target in mapping.items():
            if source.exists():
                shutil.copy(source, target)
        shots = workspace / "screenshots" / topic.id
        if shots.exists():
            shutil.copytree(shots, topic_dir / "screenshots", dirs_exist_ok=True)
        frames = workspace / "svg" / "frames" / topic.id
        if frames.exists():
            shutil.copytree(frames, topic_dir / "svg", dirs_exist_ok=True)
    archive = workspace / "final-output.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        package_root = workspace / "package"
        for file in package_root.rglob("*"):
            if file.is_file():
                bundle.write(file, file.relative_to(package_root).as_posix())
    return archive


def zip_topic(workspace: Path, analysis: ChapterAnalysis, topic_id: str) -> Path:
    topic = next(item for item in analysis.topics if item.id == topic_id)
    folder = workspace / "topic-zips"
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / f"{topic.id}.zip"
    if archive.exists():
        archive.unlink()
    topic_dir = (
        workspace
        / "package"
        / "LearnLI Visual Learning"
    )
    matches = list(topic_dir.rglob(safe_name(topic.title))) if topic_dir.exists() else []
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        if matches:
            for file in matches[0].rglob("*"):
                if file.is_file():
                    bundle.write(file, file.relative_to(matches[0].parent).as_posix())
        else:
            lesson = workspace / "html" / topic.id / "lesson.html"
            if lesson.exists():
                bundle.write(lesson, f"{safe_name(topic.title)}/lesson.html")
    return archive


def _readme(analysis: ChapterAnalysis, grade: str, subject: str) -> str:
    lines = [
        f"# {analysis.chapter_title}",
        "",
        f"Grade {grade} {subject}",
        "",
        "Open any `lesson.html` file in a browser. The lesson is self-contained and does not need a server.",
        "",
        "Each topic folder contains the lesson, the extracted teaching JSON, the storyboard, the SVG sequence data, the scientific review, and the test report.",
        "",
        "## Topics",
        "",
    ]
    for topic in analysis.topics:
        pages = topic.printed_pages or topic.pages
        span = f"pp. {pages[0]}–{pages[-1]}" if len(pages) > 1 else (f"p. {pages[0]}" if pages else "")
        lines.append(f"- {topic.title} {span}".rstrip())
    lines.extend(
        [
            "",
            "Generation uses the uploaded chapter as the source. Where a model was not used, the wording is taken from the extracted text.",
            "",
        ]
    )
    return "\n".join(lines)
