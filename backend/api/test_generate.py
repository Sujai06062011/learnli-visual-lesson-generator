"""Manual Batteries-only generation. This route does not run at startup."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from api.deps import authorize
from pipeline.batteries_test import BatteriesBusy, launch, read_status
from pipeline.pdf_extractor import PdfRejected
from services.openai_client import MissingApiKey

router = APIRouter(prefix="/test", tags=["test"], dependencies=[Depends(authorize)])


@router.post("/generate-batteries")
async def generate_batteries(file: UploadFile | None = File(default=None)) -> dict:
    """Generate only NCERT section 2.6 Batteries. Omit the file to use sample-input/lech102.pdf."""
    payload = None
    filename = None
    if file is not None and (file.filename or ""):
        payload = await file.read()
        filename = file.filename
    try:
        return launch(payload, filename)
    except MissingApiKey as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BatteriesBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PdfRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/generate-batteries/{job_id}")
def batteries_status(job_id: str) -> dict:
    if not job_id.startswith("bat_") or len(job_id) != 20:
        raise HTTPException(status_code=404, detail="Batteries test not found.")
    body = read_status(job_id)
    if body is None:
        raise HTTPException(status_code=404, detail="Batteries test not found.")
    return body
