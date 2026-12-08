"""The signed-in person for the current request and the job thread it starts."""

from __future__ import annotations

import contextvars

_actor: contextvars.ContextVar[dict] = contextvars.ContextVar(
    "learnli_actor",
    default={"id": "", "username": ""},
)
_run: contextvars.ContextVar[str] = contextvars.ContextVar("learnli_run", default="")


def set_actor(user_id: str, username: str) -> contextvars.Token:
    return _actor.set({"id": (user_id or "").strip(), "username": (username or "").strip()[:80]})


def reset_actor(token: contextvars.Token) -> None:
    _actor.reset(token)


def current_actor() -> dict:
    return dict(_actor.get())


def bind_run(run_id: str) -> None:
    _run.set(run_id or "")


def current_run() -> str:
    return _run.get()
