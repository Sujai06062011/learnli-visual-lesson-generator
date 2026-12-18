import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pipeline import content_generator, html_integrator
from schemas.models import (
    ChapterAnalysis,
    LessonContent,
    LessonStep,
    LessonSubstep,
    SequenceAnimation,
    VisualSequence,
    VisualSequences,
)


def _substep(step: int, sub: int) -> LessonSubstep:
    return LessonSubstep(
        id=f"{step}.{sub}",
        heading=f"Idea {step}.{sub}",
        description="The teaching text supports this idea with a concrete observation. Students can see what changes.",
        source_pages=[4],
    )


def _lesson(counts: list[int]) -> LessonContent:
    steps = []
    for index, count in enumerate(counts, start=1):
        steps.append(
            LessonStep(
                title=f"Section {index}",
                section_description="This section follows a heading in the topic.",
                key_point="One idea from the text.",
                substeps=[_substep(index, sub) for sub in range(1, count + 1)],
            )
        )
    return LessonContent(
        topic_id="origin",
        title="Origin of Life",
        learning_objectives=["Describe how the first cells could form."],
        steps=steps,
        equation_heading="Relations",
        equation_text="The extract isolates no equation for this topic.",
        symbols=[],
    )


def test_an_unchecked_switch_stays_off(monkeypatch):
    from pipeline import runner

    monkeypatch.setattr(runner.repository, "get_job", lambda _job_id: {"strict_layout": 0})
    assert runner._uses_strict_layout("job") is False
    monkeypatch.setattr(runner.repository, "get_job", lambda _job_id: {"strict_layout": 1})
    assert runner._uses_strict_layout("job") is True
    monkeypatch.setattr(runner.repository, "get_job", lambda _job_id: {})
    assert runner._uses_strict_layout("job") is True


def test_flexible_shape_accepts_a_shorter_lesson():
    assert content_generator._flexible_errors(_lesson([2, 3, 2, 4])) == []


def test_a_teaching_sentence_is_not_treated_as_an_exercise():
    lesson = _lesson([2, 2, 2, 2])
    lesson.steps[1].substeps[0].heading = "How current flows through a resistor"
    lesson.steps[1].substeps[0].description = "What the ammeter shows is the current in the whole circuit. Why the reading falls is the higher resistance."
    lesson.steps[2].substeps[1].heading = "Define resistance from voltage and current"
    assert content_generator._flexible_errors(lesson) == []
    assert content_generator._remaining(lesson, strict=False) == []


def test_a_numbered_exercise_heading_is_renamed_and_the_lesson_continues():
    lesson = _lesson([2, 2, 2, 2])
    lesson.steps[0].substeps[0].heading = "11.4 Calculate the current in the circuit?"
    lesson.steps[0].title = "What is Ohm's law?"
    assert any("exercise question" in error for error in content_generator._flexible_errors(lesson))
    assert content_generator._remaining(lesson, strict=False) == []
    assert lesson.steps[0].title == "Ohm's law"
    assert "Calculate" not in lesson.steps[0].substeps[0].heading
    assert not lesson.steps[0].substeps[0].heading.endswith("?")


def test_flexible_shape_rejects_the_physics_grid_and_a_padded_lesson():
    assert content_generator._flexible_errors(_lesson([3, 3, 3]))
    assert content_generator._flexible_errors(_lesson([4, 4, 4, 4, 4, 4]))


def test_biology_page_is_filled_from_the_lesson():
    lesson = _lesson([2, 2, 2, 2])
    pictures = []
    for step in lesson.steps:
        pictures.append(
            [
                VisualSequence(
                    id=sub.id,
                    html=f"<g id='flower-{sub.id}'></g>",
                    animations=[
                        SequenceAnimation(
                            target=f"#flower-{sub.id}",
                            keyframes=[{"transform": "translate(0px, 0px)"}, {"transform": "translate(40px, 0px)"}],
                        )
                    ],
                )
                for sub in step.substeps
            ]
        )
    visuals = VisualSequences(topic_id=lesson.topic_id, mainSteps=pictures)
    analysis = ChapterAnalysis(chapter_title="Evolution", chapter_number=6, grade="12", subject="Biology", topics=[])
    html = html_integrator.integrate_biology(lesson, visuals, analysis, Path("/tmp/biology-lesson.html"))
    assert "window.BIOLOGY_LESSON = {" in html
    assert "Origin of Life" in html
    assert 'id="biology-player"' in html
    assert 'id="chemicalIntroStart"' in html
    assert "\\u003cg id='flower-1.1'>\\u003c/g>" in html
    assert '"target": "#flower-1.1"' in html
    assert "element.animate" in html
