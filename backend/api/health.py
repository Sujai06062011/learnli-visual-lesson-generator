"""Health check."""

from fastapi import APIRouter

from config import settings
from database import repository

router = APIRouter()


@router.get("/health")
def health() -> dict:
    active = repository.active_job()
    return {
        "status": "ok",
        "generation_mode": settings.generation_mode,
        "active_job_id": active["id"] if active else None,
        "retention_hours": settings.job_retention_hours,
        "archive_enabled": settings.archive_enabled,
    }
