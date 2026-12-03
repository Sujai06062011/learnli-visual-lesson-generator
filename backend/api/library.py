"""Saved chapters and lesson files copied to Supabase."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from api.deps import authorize
from config import settings
from services import archive

router = APIRouter(prefix="/library", dependencies=[Depends(authorize)])

_GRADES = {"11", "12"}
_SUBJECTS = {"Physics", "Chemistry"}


@router.get("")
def saved(grade: str = Query(...), subject: str = Query(...)) -> dict:
    if grade not in _GRADES or subject not in _SUBJECTS:
        raise HTTPException(status_code=422, detail="Choose Grade 11 or 12 and Physics or Chemistry.")
    if not settings.archive_enabled:
        return {"enabled": False, "chapters": []}
    try:
        chapters = archive.list_chapters(grade, subject)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The saved chapter library could not be read.") from exc
    return {"enabled": True, "chapters": chapters}


@router.get("/file")
def file(path: str = Query(...)) -> Response:
    if not settings.archive_enabled:
        raise HTTPException(status_code=404, detail="The library is not configured.")
    try:
        content, media, name = archive.download(path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The saved file could not be downloaded.") from exc
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
