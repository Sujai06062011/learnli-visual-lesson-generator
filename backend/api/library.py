"""Saved chapters and lesson files copied to Supabase."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from api.deps import authorize
from config import settings
from services import archive

router = APIRouter(prefix="/library", dependencies=[Depends(authorize)])

@router.get("")
def saved(grade: str = Query(...), subject: str = Query(...), board: str = Query("cbse")) -> dict:
    grade = _label(grade, "grade")
    subject = _label(subject, "subject")
    board = _label(board, "board")
    if not settings.archive_enabled:
        return {"enabled": False, "chapters": []}
    try:
        chapters = archive.list_chapters(grade, subject, board)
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


def _label(value: str, name: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 80 or any(character in cleaned for character in "/\\"):
        raise HTTPException(status_code=422, detail=f"Choose a valid {name}.")
    return cleaned
