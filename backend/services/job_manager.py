"""One in-process generation at a time."""

from __future__ import annotations

import asyncio
import logging
import threading

from config import settings
from database import repository
from pipeline.runner import run_job

logger = logging.getLogger("learnli.jobs")


class JobBusy(RuntimeError):
    pass


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: str | None = None
        self._cancel: dict[str, threading.Event] = {}

    def start(
        self,
        job_id: str,
        resume_stage: str | None = None,
        topic_ids: list[str] | None = None,
        replace: bool = False,
        action: str = "generate",
        topic_label: str = "",
    ) -> None:
        with self._lock:
            active = repository.active_job()
            if active and active["id"] != job_id:
                raise JobBusy(active["id"])
            if self._current and self._current != job_id:
                raise JobBusy(self._current)
            self._current = job_id
            self._cancel[job_id] = threading.Event()
        repository.update_job(job_id, status="queued", error=None)
        _remember_actor(job_id, action, topic_label)

        def _run() -> None:
            try:
                run_job(job_id, self._cancel[job_id], resume_stage, topic_ids, replace)
            finally:
                self._finish(job_id)

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            threading.Thread(target=_run, daemon=True).start()
            return

        async def _runner() -> None:
            try:
                await asyncio.to_thread(run_job, job_id, self._cancel[job_id], resume_stage, topic_ids, replace)
            finally:
                self._finish(job_id)

        loop.create_task(_runner())

    def _finish(self, job_id: str) -> None:
        with self._lock:
            if self._current == job_id:
                self._current = None
            self._cancel.pop(job_id, None)

    def cancel(self, job_id: str) -> bool:
        event = self._cancel.get(job_id)
        if event is None:
            return False
        event.set()
        return True


def _remember_actor(job_id: str, action: str, topic_label: str) -> None:
    from services.accounts import open_run
    from services.actor import current_actor

    actor = current_actor()
    try:
        repository.update_job(job_id, actor_id=actor["id"], actor_name=actor["username"])
    except Exception:
        logger.warning("Could not store who started %s", job_id, exc_info=True)
    open_run(job_id, action=action, topic_label=topic_label)


manager = JobManager()


def ensure_capacity() -> None:
    if settings.max_concurrent_jobs < 1:
        raise JobBusy("")
