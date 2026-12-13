import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pipeline.pdf_extractor import inspect_pdf


def test_a_title_after_the_introduction_is_kept(tmp_path):
    document = pymupdf.open()
    opening = document.new_page()
    opening.insert_text((72, 80), "Chapter 1", fontsize=10)
    opening.insert_text((72, 100), "Chapter 2", fontsize=10)
    document.new_page()
    title = document.new_page()
    title.insert_text((72, 160), "CHAPTER 1", fontsize=26)
    title.insert_text((72, 220), "SEXUAL REPRODUCTION IN", fontsize=30)
    title.insert_text((72, 258), "FLOWERING PLANTS", fontsize=30)
    path = tmp_path / "chapter.pdf"
    document.save(path)
    document.close()

    found = inspect_pdf(path)
    assert found["chapter_title"] == "Sexual Reproduction in Flowering Plants"
    assert found["chapter_number"] == 1


def test_the_chemistry_sample_title_stays_the_same():
    path = ROOT / "sample-input" / "lech102.pdf"
    found = inspect_pdf(path)
    assert found["chapter_title"] == "Electrochemistry"
    assert found["chapter_number"] == 2
