"""Runtime configuration. Values are read from the environment on each access."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "templates" / "template_og_equations_adaptive_layout.html"

# Defaults live here so pipeline modules never name a model.
_MODEL_ENV = {
    "analysis": ("OPENAI_MODEL_ANALYSIS", "gpt-6.2-sol"),
    "content": ("OPENAI_MODEL_CONTENT", "gpt-6.2-sol"),
    "storyboard": ("OPENAI_MODEL_STORYBOARD", "gpt-6.2-astra"),
    "science_review": ("OPENAI_MODEL_SCIENCE_REVIEW", "gpt-6.2-astra"),
    "svg": ("OPENAI_MODEL_SVG", "gpt-6.2-astra"),
}
_REASONING_FAMILIES = {"storyboard", "science_review", "svg"}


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

    def model_for(self, family: str) -> str:
        env_name, default = _MODEL_ENV[family]
        return os.environ.get(env_name, "").strip() or default

    def reasoning_effort(self, family: str) -> str | None:
        if family not in _REASONING_FAMILIES:
            return None
        raw = os.environ.get("OPENAI_REASONING_EFFORT", "low").strip().lower()
        if raw in {"", "none", "off"}:
            return None
        return raw

    @property
    def team_access_password(self) -> str:
        return os.environ.get("TEAM_ACCESS_PASSWORD", "").strip()

    @property
    def internal_api_token(self) -> str:
        return os.environ.get("INTERNAL_API_TOKEN", "").strip()

    @property
    def model_calls_enabled(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def generation_mode(self) -> str:
        return "openai" if self.openai_api_key else "unavailable"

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
    def supabase_url(self) -> str:
        return os.environ.get("SUPABASE_URL", "").strip().rstrip("/")

    @property
    def supabase_service_role_key(self) -> str:
        return os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()

    @property
    def archive_enabled(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def openai_timeout_seconds(self) -> float:
        return _float("OPENAI_TIMEOUT_SECONDS", 90)

    @property
    def openai_reasoning_timeout_seconds(self) -> float:
        return _float("OPENAI_REASONING_TIMEOUT_SECONDS", 300)

    @property
    def max_review_attempts(self) -> int:
        return max(0, _int("MAX_REVIEW_ATTEMPTS", 2))

    @property
    def svg_concurrency(self) -> int:
        return max(1, _int("OPENAI_SVG_CONCURRENCY", 9))

    @property
    def max_topics(self) -> int:
        return max(1, _int("MAX_TOPICS", 16))

    def token_rates(self, model: str) -> tuple[float, float]:
        """Standard input and output dollars per million tokens. Env values override the published rates."""
        if "astra" in model.lower():
            return (
                _float("OPENAI_PRICE_ASTRA_INPUT_PER_MILLION", 8),
                _float("OPENAI_PRICE_ASTRA_OUTPUT_PER_MILLION", 40),
            )
        return (
            _float("OPENAI_PRICE_SOL_INPUT_PER_MILLION", 2),
            _float("OPENAI_PRICE_SOL_OUTPUT_PER_MILLION", 10),
        )

    @property
    def template_path(self) -> Path:
        override = os.environ.get("TEMPLATE_PATH", "").strip()
        return Path(override) if override else TEMPLATE_PATH

    @property
    def biology_template_path(self) -> Path:
        override = os.environ.get("BIOLOGY_TEMPLATE_PATH", "").strip()
        return Path(override) if override else ROOT / "templates" / "biology_visual_learning.html"


settings = Settings()
