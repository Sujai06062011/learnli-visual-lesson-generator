"""Delete temporary jobs after the retention window."""

from __future__ import annotations

import asyncio
import logging
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import settings
from database import repository

logger = logging.getLogger("learnli.cleanup")


async def cleanup_loop() -> None:
    while True:
        try:
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=settings.job_retention_hours)).isoformat()
            for job in repository.expired_jobs(cutoff):
                if job["status"] == "running":
                    continue
                workspace = Path(job["workspace"])
                if workspace.exists():
                    shutil.rmtree(workspace, ignore_errors=True)
                repository.delete_job(job["id"])
                logger.info("Removed expired job %s", job["id"])
        except Exception:
            logger.exception("Cleanup failed")
        await asyncio.sleep(600)


def start(loop: asyncio.AbstractEventLoop | None = None) -> None:
    try:
        running = loop or asyncio.get_running_loop()
    except RuntimeError:
        return
    running.create_task(cleanup_loop())
