"""Runtime configuration. Values are read from the environment on each access."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "templates" / "template_og_equations_adaptive_layout.html"


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return int(raw)


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return float(raw)


class Settings:
    @property
    def openai_api_key(self) -> str:
        return os.environ.get("OPENAI_API_KEY", "").strip()

    @property
    def openai_model(self) -> str:
        return os.environ.get("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"

    @property
    def team_access_password(self) -> str:
        return os.environ.get("TEAM_ACCESS_PASSWORD", "").strip()

    @property
    def internal_api_token(self) -> str:
        return os.environ.get("INTERNAL_API_TOKEN", "").strip()

    @property
    def model_calls_enabled(self) -> bool:
        """Paid model calls require a key and the team password, so a public
        deploy cannot spend API credit without the shared gate."""
        return bool(self.openai_api_key and self.team_access_password)

    @property
    def generation_mode(self) -> str:
        return "openai" if self.model_calls_enabled else "source_structured"

    @property
    def max_pdf_size_mb(self) -> int:
        return _int("MAX_PDF_SIZE_MB", 40)

    @property
    def max_pdf_pages(self) -> int:
        return _int("MAX_PDF_PAGES", 80)

    @property
    def max_concurrent_jobs(self) -> int:
        return max(1, _int("MAX_CONCURRENT_JOBS", 1))

    @property
    def job_retention_hours(self) -> float:
        return _float("JOB_RETENTION_HOURS", 2)

    @property
    def temp_work_dir(self) -> Path:
        return Path(os.environ.get("TEMP_WORK_DIR", "/tmp/learnli-jobs"))

    @property
    def frontend_origin(self) -> str:
        return os.environ.get("FRONTEND_ORIGIN", "http://127.0.0.1:3847").strip()

    @property
    def openai_timeout_seconds(self) -> float:
        return _float("OPENAI_TIMEOUT_SECONDS", 90)

    @property
    def max_review_attempts(self) -> int:
        return max(0, _int("MAX_REVIEW_ATTEMPTS", 2))

    @property
    def max_topics(self) -> int:
        return max(1, _int("MAX_TOPICS", 16))

    @property
    def template_path(self) -> Path:
        override = os.environ.get("TEMPLATE_PATH", "").strip()
        return Path(override) if override else TEMPLATE_PATH


settings = Settings()
