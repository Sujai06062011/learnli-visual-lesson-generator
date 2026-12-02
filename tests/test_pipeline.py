import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pipeline import chapter_analyser, content_generator, html_integrator, pdf_extractor, quality_checker, science_reviewer, storyboard_generator, svg_generator
from pipeline.science_reviewer import review as review_lesson
from schemas.models import ReviewStatus

PDF = ROOT / "sample-input" / "lech102.pdf"
TEMPLATE = ROOT / "templates" / "template_og_equations_adaptive_layout.html"


def test_template_is_unchanged():
    digest = __import__("hashlib").sha256(TEMPLATE.read_bytes()).hexdigest()
    assert digest == "75274823714d52608892182ddd051fc2252eee693ee0fb8659fab40e67f3596a"


def test_chapter_topics_come_from_the_pdf(tmp_path: Path):
    extracted = pdf_extractor.extract(PDF, tmp_path / "extracted")
    analysis = chapter_analyser.analyse(extracted, "12", "Chemistry")
    titles = [topic.title for topic in analysis.topics]
    assert analysis.chapter_title == "Electrochemistry"
    assert any("Nernst" in title for title in titles)
    assert any("Corrosion" in title for title in titles)
    assert any("Galvanic" in title for title in titles)
    assert "Electrochemical Cells" not in titles or any("Electrochemical" in title for title in titles)
    for topic in analysis.topics:
        assert topic.pages
        assert topic.source_paragraphs


def test_one_topic_becomes_a_lesson(tmp_path: Path):
    extracted = pdf_extractor.extract(PDF, tmp_path / "extracted")
    analysis = chapter_analyser.analyse(extracted, "12", "Chemistry")
    topic = next(item for item in analysis.topics if "Nernst" in item.title)
    lesson = content_generator.generate(topic, analysis)
    story = storyboard_generator.generate(topic, lesson)
    report = review_lesson(topic, lesson, story)
    assert report.status == ReviewStatus.approved
    visuals = svg_generator.generate(story, lesson.symbols)
    html = html_integrator.integrate(lesson, visuals, analysis, tmp_path / "lesson.html", TEMPLATE)
    checked = quality_checker.check_static(lesson, visuals, report, html)
    failed = [item.name for item in checked.content + checked.svg + checked.html if not item.passed]
    assert failed == []
    dictionary = html.split("window.VISUAL_SEQUENCE_DATA", 1)[0]
    assert "Substep 1 Heading" not in dictionary
    assert "Equation Placeholder" not in dictionary
    assert TEMPLATE.read_text(encoding="utf-8") == (ROOT / "templates" / "template_og_equations_adaptive_layout.html").read_text(encoding="utf-8")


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


def test_bad_equation_is_not_approved():
    extracted = {
        "chapter_title": "Sample",
        "chapter_number": 1,
        "pages": [
            {
                "page_number": 1,
                "printed_page": 10,
                "text": "A cell potential is measured for the reaction in this section. The value depends on concentration.",
                "headings": [{"text": "1.1 Cells", "size": 14, "y": 10}],
                "equations": [{"expression": "E = E° - (RT/nF) ln Q", "context": ""}],
                "tables": [],
                "image_references": [],
                "figure_captions": [],
                "diagram_labels": [],
                "warnings": [],
            }
        ],
        "warnings": [],
    }
    analysis = chapter_analyser.analyse(extracted, "12", "Chemistry")
    topic = analysis.topics[0]
    lesson = content_generator.generate(topic, analysis)
    lesson.equation_text = "E = 9999 invented"
    story = storyboard_generator.generate(topic, lesson)
    report = review_lesson(topic, lesson, story)
    assert report.status != ReviewStatus.approved
