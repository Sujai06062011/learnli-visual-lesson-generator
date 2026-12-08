"""One OpenAI Responses client for every intelligent stage.

Python calls this module. It does not invent topics, lessons, storyboards,
reviews, or pictures. A missing key is an error, not a switch to local generation.
"""

from __future__ import annotations

import contextvars
import json
import logging
import threading
import time
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from config import settings

logger = logging.getLogger("learnli.openai")

T = TypeVar("T", bound=BaseModel)

_job: contextvars.ContextVar[dict | None] = contextvars.ContextVar("learnli_openai_job", default=None)
_log_lock = threading.Lock()
_effort_override: contextvars.ContextVar[str | None] = contextvars.ContextVar("learnli_effort", default=None)


class MissingApiKey(RuntimeError):
    pass


def bind_job(job_id: str, workspace: Path) -> None:
    _job.set({"job_id": job_id, "workspace": str(workspace)})


def bind_reasoning_effort(effort: str | None) -> None:
    """Use this effort for later calls on this thread. None follows the environment."""
    _effort_override.set(effort)


def require_api_key() -> str:
    key = settings.openai_api_key
    if not key:
        raise MissingApiKey(
            "OPENAI_API_KEY is not set. Topic identification, lesson text, storyboards, "
            "scientific review, and SVG visuals all require the OpenAI API. "
            "This job will not switch to local text or locally drawn pictures."
        )
    return key


def complete(
    stage: str,
    schema: type[T],
    instructions: str,
    user_text: str,
    *,
    topic: str = "",
    substep: str = "",
    timeout: float | None = None,
) -> T:
    key = require_api_key()
    family = _family(stage)
    model = settings.model_for(family)
    effort = _effort_override.get() if _effort_override.get() is not None else settings.reasoning_effort(family)
    if effort == "":
        effort = None
    started = time.perf_counter()
    _record(
        stage=stage,
        topic=topic,
        substep=substep,
        model=model,
        status="started",
        duration_ms=0,
        input_tokens=None,
        output_tokens=None,
        error="",
        reasoning_effort=effort or "",
        response_id="",
    )
    waits = (5, 15, 30)
    exc: Exception | None = None
    parsed = input_tokens = output_tokens = response_id = None
    for attempt in range(len(waits) + 1):
        try:
            parsed, input_tokens, output_tokens, response_id = _parse(
                key, model, schema, instructions, user_text, timeout, effort
            )
            exc = None
            break
        except MissingApiKey:
            raise
        except Exception as caught:
            exc = caught
            if effort and _reasoning_unsupported(caught):
                logger.warning("OpenAI %s rejected reasoning effort %s; retrying without it", stage, effort)
                effort = None
                try:
                    parsed, input_tokens, output_tokens, response_id = _parse(
                        key, model, schema, instructions, user_text, timeout, None
                    )
                    exc = None
                    break
                except MissingApiKey:
                    raise
                except Exception as retry_exc:
                    exc = retry_exc
            if exc is not None and _overloaded(exc) and attempt < len(waits):
                delay = waits[attempt]
                label = f"{stage} {substep}".strip()
                logger.warning("OpenAI %s is busy. Trying again in %ss.", label, delay)
                _note_retry(label, delay)
                time.sleep(delay)
                continue
            break
    if exc is not None:
        safe = _redact(str(exc), key)
        _record(
            stage=stage,
            topic=topic,
            substep=substep,
            model=model,
            status="error",
            duration_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=None,
            output_tokens=None,
            error=safe[:500],
            reasoning_effort=effort or "",
            response_id="",
        )
        raise RuntimeError(f"OpenAI {stage} failed: {safe[:500]}") from exc
    _record(
        stage=stage,
        topic=topic,
        substep=substep,
        model=model,
        status="ok",
        duration_ms=int((time.perf_counter() - started) * 1000),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        error="",
        reasoning_effort=effort or "",
        response_id=response_id,
    )
    return parsed


def _parse(key, model, schema, instructions, user_text, timeout, effort: str | None):
    from openai import OpenAI

    if effort:
        # One full window. Repeating a 90-second cut-off was ending the storyboard before the model finished.
        request_timeout = max(timeout or 0, settings.openai_reasoning_timeout_seconds)
        retries = 0
    else:
        request_timeout = timeout or settings.openai_timeout_seconds
        retries = 2
    client = OpenAI(api_key=key, timeout=request_timeout, max_retries=retries)
    kwargs = {
        "model": model,
        "instructions": instructions,
        "input": user_text,
        "text_format": schema,
    }
    if effort:
        kwargs["reasoning"] = {"effort": effort}
    response = client.responses.parse(**kwargs)
    parsed = response.output_parsed
    if parsed is None:
        raise RuntimeError("The response had no structured output.")
    usage = getattr(response, "usage", None)
    return (
        parsed,
        getattr(usage, "input_tokens", None),
        getattr(usage, "output_tokens", None),
        str(getattr(response, "id", "") or ""),
    )


def _family(stage: str) -> str:
    if stage.startswith("svg"):
        return "svg"
    if stage.startswith("storyboard"):
        return "storyboard"
    if stage.startswith("scientific") or stage.startswith("review") or stage.startswith("repair"):
        return "science_review"
    if stage.startswith("lesson"):
        return "content"
    return "analysis"


def _overloaded(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status in {408, 409, 429, 500, 502, 503}:
        return True
    text = str(exc).lower()
    return any(
        phrase in text
        for phrase in ("overloaded", "rate limit", "try again later", "temporarily unavailable", "error code: 503", "error code: 429")
    )


def _note_retry(label: str, delay: int) -> None:
    bound = _job.get()
    if not bound:
        return
    try:
        from database import repository

        repository.add_event(
            bound["job_id"],
            f"OpenAI is busy during {label}. Trying again in {delay} seconds.",
            level="warning",
            stage_id="svg" if label.startswith("svg") else None,
        )
    except Exception:
        logger.debug("Could not record the OpenAI retry", exc_info=True)


def _reasoning_unsupported(exc: Exception) -> bool:
    text = str(exc).lower()
    if "reasoning" not in text:
        return False
    return any(word in text for word in ("unsupported", "not supported", "unknown parameter", "invalid"))


def _redact(text: str, key: str) -> str:
    if key and key in text:
        return text.replace(key, "[redacted]")
    return text


def _record(
    *,
    stage: str,
    topic: str,
    substep: str,
    model: str,
    status: str,
    duration_ms: int,
    input_tokens: int | None,
    output_tokens: int | None,
    error: str,
    reasoning_effort: str = "",
    response_id: str = "",
) -> None:
    row = {
        "stage": stage,
        "topic": topic,
        "substep": substep,
        "model": model,
        "response_id": response_id,
        "reasoning_effort": reasoning_effort,
        "status": status,
        "duration_ms": duration_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "error": error,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    logger.info("openai %s", json.dumps(row))
    bound = _job.get()
    if not bound:
        return
    path = Path(bound["workspace"]) / "openai-calls.jsonl"
    with _log_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
    if status == "ok":
        try:
            from services.accounts import note_usage

            note_usage(
                job_id=bound["job_id"],
                stage=stage,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except Exception:
            logger.exception("Could not record token use for the signed-in user")
    try:
        from database import repository

        tokens = ""
        if input_tokens is not None or output_tokens is not None:
            tokens = f" tokens in {input_tokens or 0} / out {output_tokens or 0}."
        where = topic or "chapter"
        if substep:
            where = f"{where} {substep}"
        message = f"OpenAI {stage} for {where}: {status} in {duration_ms} ms.{tokens}"
        if error:
            message = f"{message} {error}"
        repository.add_event(
            bound["job_id"],
            message[:500],
            level="error" if status == "error" else "info",
            stage_id=_stage_id(stage),
            topic_id=None,
        )
    except Exception:
        logger.exception("Could not record the OpenAI call on the job")


def _stage_id(stage: str) -> str:
    if stage.startswith("svg"):
        return "svg"
    if stage.startswith("storyboard"):
        return "storyboard"
    if stage.startswith("review") or stage.startswith("repair"):
        return "review"
    if stage.startswith("lesson"):
        return "content"
    if stage.startswith("chapter") or stage.startswith("topic"):
        return "analyse"
    return stage
