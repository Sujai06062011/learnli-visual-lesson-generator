"""Team accounts stored in Supabase.

Passwords are hashed here. The browser never sees the hash or the service key.
A missing users table leaves the shared team password in place, so a deploy can
land before the SQL is pasted. Once any user exists, only those accounts sign in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
from typing import Any
from urllib.parse import quote

import httpx

from config import settings
from services.actor import bind_run, current_actor, current_run

logger = logging.getLogger("learnli.accounts")

_USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$")
_ROUNDS = 210_000


class AuthFailed(Exception):
    def __init__(self, message: str = "That username or password is not correct.", mode: str = "ready"):
        super().__init__(message)
        self.mode = mode


class AccountsUnreachable(Exception):
    pass


class AccountRejected(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ROUNDS)
    return "pbkdf2_sha256${rounds}${salt}${digest}".format(
        rounds=_ROUNDS,
        salt=base64.urlsafe_b64encode(salt).decode("ascii"),
        digest=base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt_b64, digest_b64 = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        got = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(rounds))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def login(username: str, password: str, *, request=None) -> dict:
    typed = (username or "").strip()
    if not typed or len(typed) > 80 or not password:
        _sign_in(typed or "(blank)", "", False, request)
        raise AuthFailed("That username or password is not correct.")
    if not settings.archive_enabled:
        return _shared(typed, password, request, mode="off")
    try:
        ready = _has_users(request)
    except AccountsUnreachable:
        raise
    except _MissingTable:
        return _shared(typed, password, request, mode="missing")
    if not ready:
        return _shared(typed, password, request, mode="empty")
    found = _find_username(typed.lower(), request)
    if found is None or not found.get("active") or not verify_password(password, str(found.get("password_hash") or "")):
        _sign_in(typed, str((found or {}).get("id") or ""), False, request)
        raise AuthFailed(mode="ready")
    _sign_in(found["display_name"], found["id"], True, request)
    return {"id": found["id"], "username": found["display_name"], "source": "account"}


def create_user(username: str, password: str, *, request=None) -> dict:
    typed = (username or "").strip()
    if not _USERNAME.match(typed):
        raise AccountRejected("Use 2 to 40 letters, numbers, dots, or hyphens.")
    if len(password or "") < 8:
        raise AccountRejected("Use a password of at least 8 characters.")
    if not settings.archive_enabled:
        raise AccountsUnreachable("Accounts need Supabase on the API.")
    try:
        existing = _find_username(typed.lower(), request)
    except _MissingTable as exc:
        raise AccountsUnreachable("Run supabase/accounts.sql in the Supabase SQL editor.") from exc
    if existing:
        raise AccountRejected("That username is already in use.")
    created = _insert(
        "users",
        {
            "username": typed.lower(),
            "display_name": typed,
            "password_hash": hash_password(password),
            "active": True,
        },
        request,
    )
    return {"id": created["id"], "username": created["display_name"]}


def list_users(*, request=None) -> list[dict]:
    if not settings.archive_enabled:
        return []
    try:
        rows = _select("users", "select=id,username,display_name,active,created_at&order=created_at.asc", request)
    except (_MissingTable, AccountsUnreachable):
        return []
    return [
        {
            "id": row.get("id"),
            "username": row.get("display_name") or row.get("username"),
            "active": bool(row.get("active")),
            "created_at": row.get("created_at"),
        }
        for row in rows
    ]


def activity(*, request=None) -> dict:
    if not settings.archive_enabled:
        return {"enabled": False, "users": [], "sign_ins": [], "runs": []}
    try:
        people = list_users(request=request)
        sign_ins = _select(
            "sign_ins",
            "select=username,success,created_at&order=created_at.desc&limit=40",
            request,
        )
        runs = _select(
            "job_runs",
            "select=id,job_id,username,grade,subject,chapter_name,topic_label,action,status,started_at,finished_at&order=started_at.desc&limit=40",
            request,
        )
        calls = _select(
            "usage_calls",
            "select=run_id,username,input_tokens,output_tokens,cost_usd&order=created_at.desc&limit=2000",
            request,
        )
    except _MissingTable:
        return {"enabled": False, "users": [], "sign_ins": [], "runs": []}
    by_run: dict[str, dict] = {}
    by_user: dict[str, dict] = {}
    for call in calls:
        bucket = by_run.setdefault(str(call.get("run_id") or ""), {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
        bucket["input_tokens"] += int(call.get("input_tokens") or 0)
        bucket["output_tokens"] += int(call.get("output_tokens") or 0)
        bucket["cost_usd"] += float(call.get("cost_usd") or 0)
        name = str(call.get("username") or "")
        person = by_user.setdefault(name, {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
        person["input_tokens"] += int(call.get("input_tokens") or 0)
        person["output_tokens"] += int(call.get("output_tokens") or 0)
        person["cost_usd"] += float(call.get("cost_usd") or 0)
    for run in runs:
        totals = by_run.get(str(run.get("id") or ""), {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
        run["input_tokens"] = totals["input_tokens"]
        run["output_tokens"] = totals["output_tokens"]
        run["cost_usd"] = round(totals["cost_usd"], 4)
    return {
        "enabled": True,
        "users": [
            {
                **person,
                "input_tokens": by_user.get(person["username"], {}).get("input_tokens", 0),
                "output_tokens": by_user.get(person["username"], {}).get("output_tokens", 0),
                "cost_usd": round(by_user.get(person["username"], {}).get("cost_usd", 0.0), 4),
            }
            for person in people
        ],
        "sign_ins": sign_ins,
        "runs": runs,
    }


def open_run(job_id: str, *, action: str, topic_label: str, request=None) -> str:
    """Remember who started this run. A storage failure does not stop generation."""
    actor = current_actor()
    if not settings.archive_enabled:
        bind_run("")
        return ""
    try:
        from database import repository

        job = repository.get_job(job_id) or {}
        created = _insert(
            "job_runs",
            {
                "job_id": job_id,
                "user_id": actor["id"] or None,
                "username": actor["username"] or job.get("actor_name") or "",
                "grade": str(job.get("grade") or ""),
                "subject": str(job.get("subject") or ""),
                "chapter_name": str(job.get("chapter_name") or ""),
                "topic_label": topic_label[:240],
                "action": action[:40] or "generate",
                "status": "started",
            },
            request,
        )
    except Exception:
        logger.warning("Could not record who started %s", job_id, exc_info=True)
        bind_run("")
        return ""
    run_id = str(created.get("id") or "")
    bind_run(run_id)
    return run_id


def note_usage(
    *,
    job_id: str,
    stage: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    request=None,
) -> None:
    run_id = current_run()
    if not run_id or not settings.archive_enabled:
        return
    incoming = int(input_tokens or 0)
    outgoing = int(output_tokens or 0)
    if incoming == 0 and outgoing == 0:
        return
    actor = current_actor()
    price_in, price_out = settings.token_rates(model)
    cost = (incoming / 1_000_000) * price_in + (outgoing / 1_000_000) * price_out
    try:
        _insert(
            "usage_calls",
            {
                "run_id": run_id,
                "job_id": job_id,
                "user_id": actor["id"] or None,
                "username": actor["username"],
                "stage": stage[:80],
                "model": model[:80],
                "input_tokens": incoming,
                "output_tokens": outgoing,
                "cost_usd": round(cost, 6),
            },
            request,
        )
    except Exception:
        logger.warning("Could not record token use", exc_info=True)


def finish_run(job_id: str, status: str, *, request=None) -> None:
    run_id = current_run()
    if not run_id or not settings.archive_enabled:
        return
    try:
        _update("job_runs", f"id=eq.{quote(run_id, safe='')}", {"status": (status or "finished")[:40], "finished_at": _now()}, request)
    except Exception:
        logger.warning("Could not finish the account record for %s", job_id, exc_info=True)


def bootstrap(*, request=None) -> None:
    username = os_username()
    password = os_password()
    if not username or not password or not settings.archive_enabled:
        return
    try:
        if _find_username(username.lower(), request):
            return
        create_user(username, password, request=request)
    except _MissingTable:
        logger.warning("Account bootstrap is waiting for supabase/accounts.sql")
    except Exception:
        logger.warning("Account bootstrap did not create %s", username, exc_info=True)
    else:
        logger.info("Created the first team account %s", username)


def os_username() -> str:
    import os

    return os.environ.get("AUTH_BOOTSTRAP_USERNAME", "").strip()


def os_password() -> str:
    import os

    return os.environ.get("AUTH_BOOTSTRAP_PASSWORD", "").strip()


class _MissingTable(Exception):
    pass


def _shared(username: str, password: str, request, mode: str) -> dict:
    expected = settings.team_access_password
    if not expected or len(password) != len(expected) or not hmac.compare_digest(password, expected):
        _sign_in(username, "", False, request)
        raise AuthFailed(mode=mode)
    _sign_in(username, "", True, request)
    return {"id": "", "username": username, "source": "shared"}


def _has_users(request) -> bool:
    rows = _select("users", "select=id&limit=1", request)
    return bool(rows)


def _find_username(username: str, request) -> dict | None:
    rows = _select("users", f"select=id,username,display_name,password_hash,active&username=eq.{quote(username, safe='')}&limit=1", request)
    return rows[0] if rows else None


def _sign_in(username: str, user_id: str, success: bool, request) -> None:
    if not settings.archive_enabled or not username:
        return
    try:
        _insert(
            "sign_ins",
            {"user_id": user_id or None, "username": username[:80], "success": success},
            request,
        )
    except Exception:
        logger.warning("Could not record the sign-in", exc_info=True)


def _select(table: str, query: str, request) -> list[dict]:
    status, body = _send("GET", f"/rest/v1/{table}?{query}", None, request)
    if not isinstance(body, list):
        return []
    return body


def _insert(table: str, row: dict, request) -> dict:
    _status, body = _send("POST", f"/rest/v1/{table}", row, request, prefer="return=representation")
    if isinstance(body, list) and body:
        return body[0]
    if isinstance(body, dict) and body.get("id"):
        return body
    return {}


def _update(table: str, query: str, row: dict, request) -> None:
    _send("PATCH", f"/rest/v1/{table}?{query}", row, request, prefer="return=minimal")


def _auth_headers(key: str) -> dict[str, str]:
    # The sb_secret key is not a JWT. Sending it as a bearer token makes Supabase return 403.
    headers = {"apikey": key}
    if key.startswith("eyJ"):
        headers["authorization"] = f"Bearer {key}"
    return headers


def _send(method: str, path: str, body: dict | None, request, prefer: str | None = None) -> tuple[int, Any]:
    headers = _auth_headers(settings.supabase_service_role_key)
    headers["content-type"] = "application/json"
    if prefer:
        headers["prefer"] = prefer
    if request is not None:
        status, payload = request(method, path, headers=headers, json_body=body)
    else:
        status, payload = _http(method, path, headers, body)
    if status == 404 or _missing(payload):
        raise _MissingTable(path)
    if status >= 400:
        raise AccountsUnreachable(f"Supabase returned {status}.")
    return status, payload


def _missing(payload: Any) -> bool:
    return isinstance(payload, dict) and payload.get("code") in {"PGRST205", "42P01"}


def _http(method: str, path: str, headers: dict, body: dict | None) -> tuple[int, Any]:
    try:
        response = httpx.request(method, f"{settings.supabase_url}{path}", headers=headers, json=body, timeout=30)
    except httpx.HTTPError as exc:
        raise AccountsUnreachable("The account list could not be reached.") from exc
    if not response.content:
        return response.status_code, []
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, {"message": response.text[:200]}


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
