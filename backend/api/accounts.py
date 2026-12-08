"""Sign-in and the team activity record. The browser reaches these only through Next.js."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.deps import authorize
from services import accounts
from services.actor import current_actor, set_actor

router = APIRouter(prefix="/accounts", dependencies=[Depends(authorize)])


class LoginBody(BaseModel):
    username: str = ""
    password: str = ""


class NewUser(BaseModel):
    username: str = ""
    password: str = Field(default="", max_length=200)


@router.post("/login")
def login(body: LoginBody) -> dict:
    try:
        return accounts.login(body.username, body.password)
    except accounts.AuthFailed as exc:
        return JSONResponse(status_code=401, content={"detail": str(exc), "account_mode": exc.mode})
    except accounts.AccountsUnreachable as exc:
        raise HTTPException(status_code=503, detail="The account list could not be reached.") from exc


@router.get("/users")
def users(request: Request) -> dict:
    _require_member(request)
    return {"users": accounts.list_users()}


@router.post("/users")
def add_user(body: NewUser, request: Request) -> dict:
    _require_member(request)
    try:
        return accounts.create_user(body.username, body.password)
    except accounts.AccountRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except accounts.AccountsUnreachable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/activity")
def activity(request: Request) -> dict:
    _require_member(request)
    return accounts.activity()


def _require_member(request: Request) -> None:
    set_actor(request.headers.get("x-actor-id", ""), request.headers.get("x-actor-name", ""))
    actor = current_actor()
    if not actor["username"]:
        raise HTTPException(status_code=401, detail="Sign in required.")
