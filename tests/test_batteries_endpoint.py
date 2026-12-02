import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pipeline import pdf_extractor
from pipeline.section_slice import slice_section

PDF = ROOT / "sample-input" / "lech102.pdf"


def test_batteries_slice_stops_at_fuel_cells(tmp_path: Path):
    extracted = pdf_extractor.extract(PDF, tmp_path / "extracted")
    section = slice_section(extracted, "2.6")
    teaching = "\n".join(item["text"] for item in section["teaching"]).lower()
    assert section["title"].startswith("2.6")
    assert section["stopped_before"].startswith("2.7")
    assert "dry cell" in teaching or "dry" in teaching
    assert "lead storage" in teaching
    assert "mercury" in teaching
    assert "nickel" in teaching
    assert "fuel cell" not in teaching
    assert "why does the conductivity" not in teaching
    assert "calculate the potential of hydrogen" not in teaching


def test_endpoint_starts_a_job_without_calling_openai(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("INTERNAL_API_TOKEN", "test-token")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("pipeline.batteries_test.output_root", lambda: tmp_path / "batteries")

    def immediate(target, args=(), kwargs=None, **_ignored):
        class Runner:
            def start(self):
                target(*args)

        return Runner()

    monkeypatch.setattr("pipeline.batteries_test.threading.Thread", immediate)

    def fake_execute(job_id, pdf_path, output, source_label):
        from pipeline.batteries_test import _mark, _release

        _mark(output, job_id, "completed", "validation", source_label, completed_visuals=9)
        _release()

    monkeypatch.setattr("pipeline.batteries_test._execute", fake_execute)
    import main

    client = TestClient(main.app)
    response = client.post("/api/test/generate-batteries", headers={"x-internal-token": "test-token"})
    assert response.status_code == 200
    body = response.json()
    assert body["job_id"].startswith("bat_")
    assert body["status"] == "running"
    assert body["source"] == "sample-input/lech102.pdf"
    status = client.get(body["status_url"], headers={"x-internal-token": "test-token"})
    assert status.status_code == 200
    assert status.json()["status"] == "completed"
    assert [stage["name"] for stage in status.json()["stages"]][0] == "Source extraction"
    assert (tmp_path / "batteries" / body["job_id"]).is_dir()
