"""Add up the OpenAI call log for one job.

Tokens and call durations come from openai-calls.jsonl. Dollar cost uses the
Standard per-million rates in the environment.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from config import settings


def summarize(path: Path) -> dict:
    rows: list[dict] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return summarize_rows(rows)


def summarize_rows(rows: list[dict]) -> dict:
    finished = [row for row in rows if row.get("status") == "ok"]
    grouped: dict[str, list[dict]] = {}
    for row in finished:
        grouped.setdefault(row.get("topic") or "Chapter analysis", []).append(row)
    topics = [_bucket(title, items, rows) for title, items in grouped.items()]
    total = _bucket("Total", finished, rows)
    return {
        "input_tokens": total["input_tokens"],
        "output_tokens": total["output_tokens"],
        "duration_seconds": total["duration_seconds"],
        "elapsed_seconds": total["elapsed_seconds"],
        "cost_usd": total["cost_usd"],
        "topics": topics,
    }


def _bucket(title: str, finished: list[dict], all_rows: list[dict]) -> dict:
    key = "" if title == "Chapter analysis" else title
    related = [row for row in all_rows if (row.get("topic") or "") == key] if title != "Total" else all_rows
    input_tokens = sum(int(row.get("input_tokens") or 0) for row in finished)
    output_tokens = sum(int(row.get("output_tokens") or 0) for row in finished)
    duration_ms = sum(int(row.get("duration_ms") or 0) for row in finished)
    return {
        "title": title,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "duration_seconds": round(duration_ms / 1000),
        "elapsed_seconds": _elapsed(related, duration_ms),
        "cost_usd": _cost(finished),
    }


def _elapsed(rows: list[dict], duration_ms: int) -> int:
    stamps = [_stamp(row.get("at")) for row in rows]
    found = [item for item in stamps if item is not None]
    if len(found) >= 2:
        return max(0, int((max(found) - min(found)).total_seconds()))
    return round(duration_ms / 1000)


def _stamp(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _cost(rows: list[dict]) -> float:
    amount = 0.0
    for row in rows:
        incoming, outgoing = settings.token_rates(str(row.get("model") or ""))
        amount += (int(row.get("input_tokens") or 0) / 1_000_000) * incoming
        amount += (int(row.get("output_tokens") or 0) / 1_000_000) * outgoing
    return round(amount, 4)
