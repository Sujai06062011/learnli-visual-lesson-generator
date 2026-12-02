"""Check generated lessons against the extracted chapter. Do not approve a high-severity issue."""

from __future__ import annotations

import json
from pathlib import Path

from schemas.models import LessonContent, ReviewIssue, ReviewStatus, ScienceReview, Severity, Storyboard, TopicOutline
from services.textutil import normalise_equation, squash

def review(topic: TopicOutline, lesson: LessonContent, storyboard: Storyboard, attempts: int = 1) -> ScienceReview:
    issues: list[ReviewIssue] = []
    source_equations = [normalise_equation(item.expression) for item in topic.equations if item.expression]
    source_blob = normalise_equation(" ".join(topic.source_paragraphs))
    for line in lesson.equation_text.splitlines():
        if line.startswith("This section does not"):
            continue
        normalised = normalise_equation(line)
        if len(normalised) < 4:
            continue
        if not _equation_supported(normalised, source_equations, source_blob):
            issues.append(
                ReviewIssue(
                    severity=Severity.high,
                    description=f"Equation is not in the extracted section: {line}",
                    topic_id=topic.id,
                    substep_id="2.3",
                    source_page=(topic.printed_pages or topic.pages or [None])[0],
                    suggested_correction="Replace it with an equation extracted from the same pages, or remove it.",
                )
            )
    for step in lesson.steps:
        if len(step.substeps) != 3:
            issues.append(
                ReviewIssue(
                    severity=Severity.high,
                    description=f"{step.title} does not have three substeps.",
                    topic_id=topic.id,
                    suggested_correction="Rebuild the 3×3 sequence from the section text.",
                )
            )
        for substep in step.substeps:
            if len(squash(substep.description)) < 40:
                issues.append(
                    ReviewIssue(
                        severity=Severity.high,
                        description=f"Substep {substep.id} has too little explanation.",
                        topic_id=topic.id,
                        substep_id=substep.id,
                        suggested_correction="Use a sentence from the extracted section.",
                    )
                )
            if not substep.source_pages and not substep.printed_pages:
                issues.append(
                    ReviewIssue(
                        severity=Severity.medium,
                        description=f"Substep {substep.id} has no source page.",
                        topic_id=topic.id,
                        substep_id=substep.id,
                        suggested_correction="Attach the section page range.",
                    )
                )
    if len(storyboard.slots) != 9:
        issues.append(
            ReviewIssue(
                severity=Severity.high,
                description="The storyboard does not have nine slots.",
                topic_id=topic.id,
                suggested_correction="Regenerate the storyboard from the lesson.",
            )
        )
    for slot in storyboard.slots:
        if slot.visual.show_electrons and slot.visual.electron_direction == "none":
            issues.append(
                ReviewIssue(
                    severity=Severity.high,
                    description=f"Substep {slot.substep_id} animates electrons without a stated direction.",
                    topic_id=topic.id,
                    substep_id=slot.substep_id,
                    suggested_correction="Turn electron motion off.",
                )
            )
    if topic.misconceptions and not lesson.misconception:
        issues.append(
            ReviewIssue(
                severity=Severity.low,
                description="The section mentions a caution that is not in the lesson note.",
                topic_id=topic.id,
                suggested_correction="Copy that caution into the misconception field.",
            )
        )
    status = ReviewStatus.approved
    if any(issue.severity == Severity.high for issue in issues):
        status = ReviewStatus.needs_revision
    elif any(issue.severity == Severity.medium for issue in issues):
        status = ReviewStatus.approved
    notes = []
    if topic.requires_interactive_3d:
        notes.append("A flat SVG cannot honestly represent the requested 3D interaction. Human review is required.")
        status = ReviewStatus.human_review_required
    return ScienceReview(topic_id=topic.id, status=status, attempts=attempts, issues=issues, notes=notes)


def repair(topic: TopicOutline, lesson: LessonContent, storyboard: Storyboard, report: ScienceReview) -> tuple[LessonContent, Storyboard]:
    supported = [item.expression for item in topic.equations]
    kept = []
    for line in lesson.equation_text.splitlines():
        if line.startswith("This section does not"):
            kept.append(line)
            continue
        if _equation_supported(normalise_equation(line), [normalise_equation(item) for item in supported], ""):
            kept.append(line)
    if not kept:
        lesson.equation_text = "\n".join(supported[:6]) or "This section does not isolate a single equation in the extracted text."
    else:
        lesson.equation_text = "\n".join(kept)
    pool = [squash(paragraph) for paragraph in topic.source_paragraphs if len(squash(paragraph)) > 40]
    for step in lesson.steps:
        while len(step.substeps) < 3 and pool:
            step.substeps.append(step.substeps[-1].model_copy(deep=True))
        for substep in step.substeps:
            if len(squash(substep.description)) < 40 and pool:
                substep.description = pool[0]
                substep.teacher_explanation = pool[0]
            if not substep.source_pages:
                substep.source_pages = topic.pages
                substep.printed_pages = topic.printed_pages
    if lesson.misconception == "" and topic.misconceptions:
        lesson.misconception = topic.misconceptions[0]
    for slot in storyboard.slots:
        if slot.visual.show_electrons and slot.visual.electron_direction == "none":
            slot.visual.show_electrons = False
            slot.animation = "Labels appear without an electron path, because the section does not state a direction."
        if slot.equation and not _equation_supported(
            normalise_equation(slot.equation),
            [normalise_equation(item) for item in supported],
            "",
        ):
            slot.equation = supported[0] if supported else ""
            slot.visual.equation = slot.equation
    return lesson, storyboard


def _equation_supported(normalised: str, source_equations: list[str], source_blob: str) -> bool:
    if not normalised:
        return True
    for source in source_equations:
        if not source:
            continue
        if normalised in source or source in normalised:
            return True
    return bool(source_blob and normalised in source_blob)


def save_review(report: ScienceReview, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")


def load_review(path: Path) -> ScienceReview:
    return ScienceReview.model_validate(json.loads(path.read_text(encoding="utf-8")))
