"""SQLite metadata for in-process generation jobs.

The database lives on the temporary disk. A process restart does not resume
a running generation; startup marks leftover running jobs as failed.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from config import settings
from schemas.models import STAGE_SPECS

_lock = threading.Lock()
_connection: sqlite3.Connection | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    global _connection
    if _connection is not None:
        return _connection
    path = settings.temp_work_dir
    path.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path / "jobs.sqlite", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            grade TEXT NOT NULL,
            subject TEXT NOT NULL,
            chapter_name TEXT,
            detected_chapter_name TEXT,
            chapter_number INTEGER,
            filename TEXT,
            size_bytes INTEGER,
            page_count INTEGER,
            status TEXT NOT NULL,
            percentage REAL NOT NULL DEFAULT 0,
            current_stage TEXT,
            current_topic TEXT,
            error TEXT,
            warnings_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            workspace TEXT NOT NULL,
            generation_mode TEXT,
            eta_seconds INTEGER,
            resume_topic_index INTEGER NOT NULL DEFAULT 0,
            resume_stage TEXT,
            actor_id TEXT NOT NULL DEFAULT '',
            actor_name TEXT NOT NULL DEFAULT '',
            strict_layout INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS stages (
            job_id TEXT NOT NULL,
            stage_id TEXT NOT NULL,
            name TEXT NOT NULL,
            position INTEGER NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '',
            skip_reason TEXT NOT NULL DEFAULT '',
            fraction REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (job_id, stage_id)
        );
        CREATE TABLE IF NOT EXISTS topics (
            job_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            title TEXT NOT NULL,
            position INTEGER NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            review_status TEXT NOT NULL DEFAULT '',
            qa_status TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (job_id, topic_id)
        );
        CREATE TABLE IF NOT EXISTS topic_stages (
            job_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            stage_id TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (job_id, topic_id, stage_id)
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            level TEXT NOT NULL,
            stage_id TEXT,
            topic_id TEXT,
            message TEXT NOT NULL
        );
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    if "actor_id" not in columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN actor_id TEXT NOT NULL DEFAULT ''")
    if "actor_name" not in columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN actor_name TEXT NOT NULL DEFAULT ''")
    if "strict_layout" not in columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN strict_layout INTEGER NOT NULL DEFAULT 1")
    _connection = conn
    return conn


def init() -> None:
    with _lock:
        conn = _connect()
        rows = conn.execute("SELECT id FROM jobs WHERE status = 'running'").fetchall()
        if not rows:
            return
        message = (
            "The server restarted while this job was running. "
            "The in-memory generation was not resumed. Start a new job."
        )
        for row in rows:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error = ?, finished_at = ? WHERE id = ?",
                (message, utc_now(), row["id"]),
            )
            conn.execute(
                """
                UPDATE stages SET status = 'failed', error = ?, updated_at = ?
                WHERE job_id = ? AND status = 'in_progress'
                """,
                (message, utc_now(), row["id"]),
            )
        conn.commit()


def _job_from_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    data["warnings"] = json.loads(data.pop("warnings_json") or "[]")
    return data


def create_job(record: dict[str, Any]) -> None:
    with _lock:
        conn = _connect()
        record.setdefault("strict_layout", 1)
        conn.execute(
            """
            INSERT INTO jobs (
                id, grade, subject, chapter_name, detected_chapter_name, chapter_number,
                filename, size_bytes, page_count, status, percentage, current_stage,
                created_at, workspace, generation_mode, warnings_json, strict_layout
            ) VALUES (
                :id, :grade, :subject, :chapter_name, :detected_chapter_name, :chapter_number,
                :filename, :size_bytes, :page_count, :status, 4, 'upload',
                :created_at, :workspace, :generation_mode, :warnings_json, :strict_layout
            )
            """,
            record,
        )
        now = utc_now()
        for index, (stage_id, name, _weight, _scoped) in enumerate(STAGE_SPECS):
            status = "completed" if stage_id == "upload" else "pending"
            detail = "PDF accepted." if stage_id == "upload" else ""
            conn.execute(
                """
                INSERT INTO stages (job_id, stage_id, name, position, status, detail, updated_at, fraction)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (record["id"], stage_id, name, index, status, detail, now, 1 if status == "completed" else 0),
            )
        conn.execute(
            """
            INSERT INTO events (job_id, created_at, level, stage_id, message)
            VALUES (?, ?, 'info', 'upload', ?)
            """,
            (record["id"], now, f"Accepted {record['filename']}."),
        )
        conn.commit()


def get_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        row = _connect().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _job_from_row(row)


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    if "warnings" in fields:
        fields["warnings_json"] = json.dumps(fields.pop("warnings"))
    assignments = ", ".join(f"{key} = ?" for key in fields)
    with _lock:
        _connect().execute(
            f"UPDATE jobs SET {assignments} WHERE id = ?",
            (*fields.values(), job_id),
        )
        _connect().commit()


def list_stages(job_id: str) -> list[dict[str, Any]]:
    with _lock:
        rows = _connect().execute(
            "SELECT * FROM stages WHERE job_id = ? ORDER BY position",
            (job_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def set_stage(
    job_id: str,
    stage_id: str,
    status: str,
    detail: str = "",
    error: str = "",
    skip_reason: str = "",
    fraction: float | None = None,
) -> None:
    with _lock:
        current = _connect().execute(
            "SELECT fraction FROM stages WHERE job_id = ? AND stage_id = ?",
            (job_id, stage_id),
        ).fetchone()
        if current is None:
            return
        next_fraction = current["fraction"] if fraction is None else fraction
        _connect().execute(
            """
            UPDATE stages
            SET status = ?, detail = ?, error = ?, skip_reason = ?, fraction = ?, updated_at = ?
            WHERE job_id = ? AND stage_id = ?
            """,
            (status, detail, error, skip_reason, next_fraction, utc_now(), job_id, stage_id),
        )
        _connect().commit()


def replace_topics(job_id: str, topics: list[dict[str, str]]) -> None:
    with _lock:
        conn = _connect()
        conn.execute("DELETE FROM topics WHERE job_id = ?", (job_id,))
        conn.execute("DELETE FROM topic_stages WHERE job_id = ?", (job_id,))
        for position, topic in enumerate(topics):
            conn.execute(
                """
                INSERT INTO topics (job_id, topic_id, title, position, status, detail)
                VALUES (?, ?, ?, ?, 'pending', '')
                """,
                (job_id, topic["id"], topic["title"], position),
            )
        conn.commit()


def list_topics(job_id: str) -> list[dict[str, Any]]:
    with _lock:
        rows = _connect().execute(
            "SELECT * FROM topics WHERE job_id = ? ORDER BY position",
            (job_id,),
        ).fetchall()
        topics = [dict(row) for row in rows]
        stage_rows = _connect().execute(
            "SELECT * FROM topic_stages WHERE job_id = ?",
            (job_id,),
        ).fetchall()
    grouped: dict[str, list[dict[str, str]]] = {}
    for row in stage_rows:
        grouped.setdefault(row["topic_id"], []).append(
            {"stage_id": row["stage_id"], "status": row["status"], "detail": row["detail"]}
        )
    for topic in topics:
        topic["stages"] = grouped.get(topic["topic_id"], [])
    return topics


def update_topic(job_id: str, topic_id: str, **fields: Any) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{key} = ?" for key in fields)
    with _lock:
        _connect().execute(
            f"UPDATE topics SET {assignments} WHERE job_id = ? AND topic_id = ?",
            (*fields.values(), job_id, topic_id),
        )
        _connect().commit()


def set_topic_stage(job_id: str, topic_id: str, stage_id: str, status: str, detail: str = "") -> None:
    with _lock:
        _connect().execute(
            """
            INSERT INTO topic_stages (job_id, topic_id, stage_id, status, detail)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(job_id, topic_id, stage_id)
            DO UPDATE SET status = excluded.status, detail = excluded.detail
            """,
            (job_id, topic_id, stage_id, status, detail),
        )
        _connect().commit()


def add_event(
    job_id: str,
    message: str,
    level: str = "info",
    stage_id: str | None = None,
    topic_id: str | None = None,
) -> None:
    with _lock:
        _connect().execute(
            """
            INSERT INTO events (job_id, created_at, level, stage_id, topic_id, message)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (job_id, utc_now(), level, stage_id, topic_id, message),
        )
        _connect().commit()


def events_after(job_id: str, after_id: int, limit: int = 100) -> list[dict[str, Any]]:
    with _lock:
        rows = _connect().execute(
            """
            SELECT * FROM events
            WHERE job_id = ? AND id > ?
            ORDER BY id
            LIMIT ?
            """,
            (job_id, after_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def recent_events(job_id: str, limit: int = 12) -> list[dict[str, Any]]:
    with _lock:
        rows = _connect().execute(
            """
            SELECT * FROM events WHERE job_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (job_id, limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]


def active_job() -> dict[str, Any] | None:
    with _lock:
        row = _connect().execute(
            "SELECT * FROM jobs WHERE status IN ('running', 'queued') ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        return _job_from_row(row)


def expired_jobs(before_iso: str) -> list[dict[str, Any]]:
    with _lock:
        rows = _connect().execute(
            """
            SELECT * FROM jobs
            WHERE status != 'running' AND created_at < ?
            """,
            (before_iso,),
        ).fetchall()
        return [_job_from_row(row) for row in rows if row is not None]


def delete_job(job_id: str) -> None:
    with _lock:
        conn = _connect()
        for table in ("events", "topic_stages", "topics", "stages", "jobs"):
            column = "id" if table == "jobs" else "job_id"
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (job_id,))
        conn.commit()


def reset_for_tests() -> None:
    global _connection
    with _lock:
        if _connection is not None:
            _connection.close()
            _connection = None
