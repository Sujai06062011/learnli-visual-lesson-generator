import json
import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pipeline import chapter_analyser, content_generator, html_integrator, pdf_extractor, quality_checker, science_reviewer, storyboard_generator, svg_generator
from schemas.models import (
    ChapterAnalysis,
    LessonContent,
    LessonStep,
    LessonSubstep,
    ReviewIssue,
    ReviewStatus,
    ScienceReview,
    Severity,
    StorySlot,
    Storyboard,
    SymbolHelp,
    TopicOutline,
    VisualPlan,
    VisualSequence,
    VisualSequences,
)
from schemas.openai_models import ChapterAI, SvgMotion, SvgPicture, SymbolSvgSet, TopicAI
from services.openai_client import MissingApiKey, require_api_key

PDF = ROOT / "sample-input" / "lech102.pdf"
TEMPLATE = ROOT / "templates" / "template_og_equations_adaptive_layout.html"


def _visual() -> VisualPlan:
    return VisualPlan(family="conductivity", phase=0, caption="Ions move")


def _lesson(topic_id: str = "conductivity") -> LessonContent:
    steps = []
    for step in range(1, 4):
        substeps = []
        for sub in range(1, 4):
            substeps.append(
                LessonSubstep(
                    id=f"{step}.{sub}",
                    heading=f"Part {step}.{sub}",
                    description="Ions in the salt solution carry charge between the plates, so the meter responds. Distilled water does not.",
                    teacher_explanation="The extract says electrolytes conduct because ions are free to move.",
                    source_pages=[11],
                )
            )
        steps.append(LessonStep(title=f"Step {step}", section_description="Compare the solutions.", key_point="Mobile ions conduct.", substeps=substeps))
    return LessonContent(
        topic_id=topic_id,
        title="Conductivity of Solutions",
        learning_objectives=["Tell which solutions conduct."],
        steps=steps,
        equation_heading="Relations",
        equation_text="The extract does not isolate one equation for this comparison.",
        symbols=[SymbolHelp(symbol="κ", meaning="conductivity")],
        generation_mode="openai",
    )


def _story(topic_id: str = "conductivity") -> Storyboard:
    slots = []
    for step in range(1, 4):
        for sub in range(1, 4):
            slots.append(
                StorySlot(
                    substep_id=f"{step}.{sub}",
                    scene_title=f"Scene {step}.{sub}",
                    learning_objective="See which solution conducts.",
                    scientific_explanation="Salt solution has mobile ions.",
                    objects=[{"name": f"Beaker {step}.{sub}", "role": "solution"}],
                    initial_state=f"Beaker {step}.{sub} is still.",
                    final_state="The salt beaker's meter is lit.",
                    animation=f"Ions in beaker {step}.{sub} drift toward the plates.",
                    narration="Watch the salt solution.",
                    expected_observation="The salt meter responds.",
                    visual=_visual(),
                )
            )
    return Storyboard(topic_id=topic_id, title="Conductivity of Solutions", slots=slots)


def _svg(substep: str) -> str:
    offset = int(substep.replace(".", ""))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="680" height="420" viewBox="0 0 680 420">'
        f'<text id="label-{substep}" x="{40 + offset}" y="64" font-size="18">Solution {substep}</text>'
        f'<circle id="ion-{substep}" cx="{100 + offset * 12}" cy="{140 + offset * 4}" r="8" fill="#0F6E6B"/>'
        f"</svg>"
    )


def _motion(substep: str) -> SvgMotion:
    return SvgMotion(
        target_id=f"ion-{substep}",
        property_name="transform",
        start_value="translate(0px, 0px)",
        end_value=f"translate({40 + int(substep.replace('.', ''))}px, 0px)",
    )


def test_template_is_unchanged():
    digest = __import__("hashlib").sha256(TEMPLATE.read_bytes()).hexdigest()
    assert digest == "75274823714d52608892182ddd051fc2252eee693ee0fb8659fab40e67f3596a"


def test_extractor_reads_the_chapter_text(tmp_path: Path):
    extracted = pdf_extractor.extract(PDF, tmp_path / "extracted")
    headings = [heading["text"] for page in extracted["pages"] for heading in page["headings"]]
    assert extracted["chapter_title"] == "Electrochemistry"
    assert any("Nernst" in heading for heading in headings)
    assert any("Galvanic" in heading for heading in headings)
    exercises = [
        block["text"]
        for page in extracted["pages"]
        for block in page["blocks"]
        if block["role"] == "exercise"
    ]
    concept = "\n".join(page["text"] for page in extracted["pages"])
    assert any("Calculate the potential of hydrogen electrode" in item for item in exercises)
    assert "Calculate the potential of hydrogen electrode" not in concept
    packet = chapter_analyser._source_packet(extracted)
    question = "Calculate the potential of hydrogen electrode"
    position = packet.find(question)
    assert position > 0
    before = packet[max(0, position - 500) : position]
    assert "Exercise questions" in before
    assert "Teaching text:" not in before.split("Exercise questions")[-1]


def test_topics_come_from_the_model_response(monkeypatch, tmp_path: Path):
    def fake_complete(stage, schema, instructions, user_text, topic="", substep="", timeout=None):
        assert stage == "chapter-analysis"
        assert "2.4 Conductance" in user_text or "Conductance" in user_text
        return ChapterAI(
            chapter_title="Electrochemistry",
            chapter_number=2,
            topics=[
                TopicAI(
                    title="Conductivity of Solutions – Which Solution Conducts Electricity?",
                    pages=[11, 12],
                    source_paragraphs=["A solution of an electrolyte conducts electricity because of the movement of ions."],
                    experiments=["Compare salt solution with distilled water."],
                )
            ],
        )

    monkeypatch.setattr("pipeline.chapter_analyser.complete", fake_complete)
    extracted = pdf_extractor.extract(PDF, tmp_path / "extracted")
    analysis = chapter_analyser.analyse(extracted, "12", "Chemistry", tmp_path / "chapter_analysis.json")
    assert analysis.topics[0].title.startswith("Conductivity of Solutions")
    assert analysis.generation_mode == "openai"
    assert "2.4 Conductance of Electrolytic Solutions" not in [topic.title for topic in analysis.topics]
    saved = json.loads((tmp_path / "chapter_analysis.json").read_text(encoding="utf-8"))
    assert saved["topics"][0]["title"].startswith("Conductivity of Solutions")


def test_lesson_storyboard_review_and_svgs_call_the_client(monkeypatch, tmp_path: Path):
    calls: list[str] = []

    def fake_complete(stage, schema, instructions, user_text, topic="", substep="", timeout=None):
        calls.append(f"{stage}:{substep}")
        if stage == "lesson-content":
            return _lesson()
        if stage == "storyboard":
            return _story()
        if stage == "scientific-review":
            return ScienceReview(topic_id="conductivity", status=ReviewStatus.approved)
        if stage == "svg":
            return SvgPicture(
                svg=_svg(substep),
                motions=[_motion(substep)],
            )
        if stage == "svg-symbols":
            return SymbolSvgSet(symbols=[])
        raise AssertionError(stage)

    monkeypatch.setattr("pipeline.content_generator.complete", fake_complete)
    monkeypatch.setattr("pipeline.storyboard_generator.complete", fake_complete)
    monkeypatch.setattr("pipeline.science_reviewer.complete", fake_complete)
    monkeypatch.setattr("pipeline.svg_generator.complete", fake_complete)
    topic = TopicOutline(id="conductivity", title="Conductivity of Solutions", source_paragraphs=["Ions move."], pages=[11])
    analysis = ChapterAnalysis(chapter_title="Electrochemistry", grade="12", subject="Chemistry", topics=[topic], generation_mode="openai")
    lesson = content_generator.generate(topic, analysis)
    story = storyboard_generator.generate(topic, lesson)
    report = science_reviewer.review(topic, lesson, story)
    visuals = svg_generator.generate(story, lesson.symbols, frame_dir=tmp_path / "frames")
    html = html_integrator.integrate(lesson, visuals, analysis, tmp_path / "lesson.html", TEMPLATE)
    checked = quality_checker.check_static(lesson, visuals, report, html)
    failed = [item.name for item in checked.content + checked.svg + checked.html if not item.passed]
    assert failed == []
    assert sorted(call for call in calls if call.startswith("svg:")) == sorted(
        f"svg:{step}.{sub}" for step in range(1, 4) for sub in range(1, 4)
    )
    assert (tmp_path / "frames" / "1.1.svg").exists()
    assert "def _apparatus" not in (ROOT / "backend" / "pipeline" / "svg_generator.py").read_text(encoding="utf-8")


def test_a_rejected_svg_is_sent_back_and_not_drawn_locally(monkeypatch):
    seen: list[str] = []
    stages: list[str] = []

    def fake_complete(stage, schema, instructions, user_text, topic="", substep="", timeout=None):
        seen.append(user_text)
        stages.append(stage)
        if stage == "svg-symbols":
            return SymbolSvgSet(symbols=[])
        if "validation_errors" not in user_text:
            return SvgPicture(svg="<svg></svg>", motions=[])
        return SvgPicture(
            svg=_svg(substep),
            motions=[_motion(substep)],
        )

    monkeypatch.setattr("pipeline.svg_generator.complete", fake_complete)
    visuals = svg_generator.generate(_story(), [])
    assert len(visuals.mainSteps[0]) == 3
    assert any("validation_errors" in text for text in seen)
    assert stages.count("svg") == 9
    assert stages.count("svg-correction") == 9
    assert "Salt bridge" not in visuals.mainSteps[0][0].html


def test_a_kept_picture_does_not_fail_the_finished_lesson():
    lesson = _lesson()
    for step in lesson.steps:
        for substep in step.substeps:
            substep.source_pages = []
    pictures = [
        [VisualSequence(id=substep.id, html="<svg></svg>") for substep in step.substeps]
        for step in lesson.steps
    ]
    visuals = VisualSequences(topic_id=lesson.topic_id, mainSteps=pictures)
    report = ScienceReview(topic_id=lesson.topic_id, status=ReviewStatus.approved)
    html = (
        "<!doctype html><html>"
        + lesson.title
        + " window.TOPIC_DICTIONARY = { window.VISUAL_SEQUENCE_DATA = { visual-1-1"
        + ' id="visual-sequence-runtime" id="startLearningButton"'
    )
    checked = quality_checker.check_static(lesson, visuals, report, html)
    assert checked.status == "passed"


def test_a_picture_that_stays_imperfect_does_not_stop_the_topic(monkeypatch):
    def fake_complete(stage, schema, instructions, user_text, topic="", substep="", timeout=None):
        if stage == "svg-symbols":
            return SymbolSvgSet(symbols=[])
        return SvgPicture(svg="<svg></svg>", motions=[])

    monkeypatch.setattr("pipeline.svg_generator.complete", fake_complete)
    visuals = svg_generator.generate(_story(), [])
    assert len([item for group in visuals.mainSteps for item in group]) == 9
    assert visuals.notes
    assert any("2.1" in note for note in visuals.notes)


def test_the_nine_pictures_are_requested_together(monkeypatch):
    def fake_complete(stage, schema, instructions, user_text, topic="", substep="", timeout=None):
        time.sleep(0.2)
        if stage == "svg-symbols":
            return SymbolSvgSet(symbols=[])
        return SvgPicture(svg=_svg(substep), motions=[_motion(substep)])

    monkeypatch.setattr("pipeline.svg_generator.complete", fake_complete)
    started = time.perf_counter()
    visuals = svg_generator.generate(_story(), [])
    elapsed = time.perf_counter() - started
    assert elapsed < 1.2
    assert len(visuals.mainSteps[0]) == 3
    assert len(visuals.mainSteps[2]) == 3


def test_approval_with_a_high_issue_is_not_accepted(monkeypatch):
    def fake_complete(stage, schema, instructions, user_text, topic="", substep="", timeout=None):
        return ScienceReview(
            topic_id="conductivity",
            status=ReviewStatus.approved,
            issues=[ReviewIssue(severity=Severity.high, description="The voltage 9 V is not in the extract.", topic_id="conductivity", substep_id="1.1")],
        )

    monkeypatch.setattr("pipeline.science_reviewer.complete", fake_complete)
    topic = TopicOutline(id="conductivity", title="Conductivity of Solutions", source_paragraphs=["Ions move."])
    report = science_reviewer.review(topic, _lesson(), _story())
    assert report.status == ReviewStatus.needs_revision


def test_each_stage_uses_its_configured_model(monkeypatch):
    for name in (
        "OPENAI_MODEL_ANALYSIS",
        "OPENAI_MODEL_CONTENT",
        "OPENAI_MODEL_STORYBOARD",
        "OPENAI_MODEL_SCIENCE_REVIEW",
        "OPENAI_MODEL_SVG",
        "OPENAI_REASONING_EFFORT",
    ):
        monkeypatch.delenv(name, raising=False)
    from config import settings
    from services.openai_client import _family

    assert settings.model_for(_family("chapter-analysis")) == "gpt-6.2-sol"
    assert settings.model_for(_family("lesson-content")) == "gpt-6.2-sol"
    assert settings.model_for(_family("lesson-content-correction")) == "gpt-6.2-sol"
    assert settings.model_for(_family("storyboard")) == "gpt-6.2-astra"
    assert settings.model_for(_family("storyboard-correction")) == "gpt-6.2-astra"
    assert settings.model_for(_family("scientific-review")) == "gpt-6.2-astra"
    assert settings.model_for(_family("scientific-repair")) == "gpt-6.2-astra"
    assert settings.model_for(_family("svg")) == "gpt-6.2-astra"
    assert settings.model_for(_family("svg-correction")) == "gpt-6.2-astra"
    for stage in ("storyboard", "scientific-review", "svg", "svg-correction"):
        assert settings.reasoning_effort(_family(stage)) == "low"
    assert settings.reasoning_effort(_family("chapter-analysis")) is None
    assert settings.reasoning_effort(_family("lesson-content")) is None
    monkeypatch.setenv("OPENAI_MODEL_SVG", "custom-svg-model")
    assert settings.model_for("svg") == "custom-svg-model"


def test_reasoning_is_sent_only_for_the_astra_stages(monkeypatch):
    import openai

    captured: list[dict] = []

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        @property
        def responses(self):
            return self

        def parse(self, **kwargs):
            captured.append(kwargs)

            class Response:
                output_parsed = ChapterAI(chapter_title="Sample", topics=[TopicAI(title="Ions", source_paragraphs=["Ions move."])])
                usage = None

            return Response()

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-value")
    from services.openai_client import _parse

    _parse("sk-test-value", "gpt-6.2-astra", ChapterAI, "draw", "scene", None, "high")
    _parse("sk-test-value", "gpt-6.2-sol", ChapterAI, "analyse", "pages", None, None)
    assert captured[0]["reasoning"] == {"effort": "high"}
    assert "temperature" not in captured[0]
    assert "temperature" not in captured[1]
    assert "reasoning" not in captured[1]
    assert "sk-test-value" not in json.dumps({key: value for key, value in captured[0].items() if key != "text_format"})


def test_an_embedded_gif_is_sent_back_for_correction():
    from pipeline.svg_generator import _problems

    from schemas.models import SequenceAnimation

    svg = '<svg width="680" height="420" viewBox="0 0 680 420"><image href="cell.gif"/></svg>'
    problems = _problems("visual-1-1", svg, [SequenceAnimation(target="#ion", keyframes=[{"opacity": "0"}, {"opacity": "1"}])])
    assert any("GIF" in problem or "image" in problem for problem in problems)


def test_label_placement_does_not_reject_the_picture():
    from pipeline.svg_generator import _problems
    from schemas.models import SequenceAnimation

    svg = (
        '<svg width="680" height="420" viewBox="0 0 680 420">'
        '<g transform="translate(80, 60)">'
        '<text font-size="16"><tspan x="12" y="18">PbSO₄</tspan></text>'
        '<text x="20" y="40">Lead grid packed with PbO₂: cathode</text>'
        "</g>"
        "<text>PbSO₄</text>"
        '<circle id="plate" cx="140" cy="180" r="16"/>'
        "</svg>"
    )
    motion = SequenceAnimation(
        target="#plate",
        keyframes=[{"transform": "translate(0px, 0px)"}, {"transform": "translate(40px, 0px)"}],
    )
    assert _problems("visual-2-2", svg, [motion]) == []
    far = '<svg width="680" height="420" viewBox="0 0 680 420"><text x="900" y="40">PbSO₄</text><circle id="plate" cx="80" cy="80" r="8"/></svg>'
    checks = quality_checker._check_svg("visual-2-2", far)
    assert any(item.name.endswith("text inside canvas") and not item.passed for item in checks)
    assert _problems("visual-2-2", far, [motion]) == []


def test_an_exercise_question_is_rejected_as_a_heading():
    lesson = _lesson()
    lesson.steps[0].substeps[0].heading = "2.4 Calculate the potential of hydrogen electrode"
    errors = content_generator._shape_errors(lesson)
    assert any("exercise question" in error for error in errors)


def test_missing_api_key_is_an_error(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(MissingApiKey):
        require_api_key()


def test_upload_rejects_a_non_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMP_WORK_DIR", str(tmp_path))
    monkeypatch.setenv("INTERNAL_API_TOKEN", "test-token")
    from database import repository
    import main

    repository.reset_for_tests()
    repository.init()
    client = TestClient(main.app)
    response = client.post(
        "/api/jobs",
        data={"grade": "12", "subject": "Chemistry"},
        files={"file": ("notes.txt", b"not a pdf", "text/plain")},
        headers={"x-internal-token": "test-token"},
    )
    assert response.status_code == 422


@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY is not available in this environment")
def test_live_structured_response():
    from schemas.openai_models import ChapterAI
    from services.openai_client import complete

    result = complete(
        "chapter-analysis",
        ChapterAI,
        "Return one topic from the user text. Do not add facts that are not there.",
        "Page 1. Heading: Sample. A salt solution conducts because ions move. Distilled water does not.",
    )
    assert result.topics
    assert result.topics[0].title
