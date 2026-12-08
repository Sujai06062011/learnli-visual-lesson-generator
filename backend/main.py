"""LearnLI Visual Generator API."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import accounts, health, jobs, library, test_generate
from config import settings
from database import repository
from services.cleanup import cleanup_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.temp_work_dir.mkdir(parents=True, exist_ok=True)
    repository.init()
    from services.accounts import bootstrap

    bootstrap()
    import asyncio

    task = asyncio.create_task(cleanup_loop())
    yield
    task.cancel()


app = FastAPI(title="LearnLI Visual Generator", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)
app.include_router(health.router, prefix="/api")
app.include_router(accounts.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(library.router, prefix="/api")
app.include_router(test_generate.router, prefix="/api")
