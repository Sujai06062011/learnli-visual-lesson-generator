"""Request checks shared by the API."""

from __future__ import annotations

import hmac

from fastapi import HTTPException, Request

from config import settings
from services.actor import set_actor


async def authorize(request: Request) -> None:
    # This stays async. A normal function runs on a side thread, and the signed-in name set there is discarded before the route runs.
    set_actor(request.headers.get("x-actor-id", ""), request.headers.get("x-actor-name", ""))
    expected = settings.internal_api_token
    supplied = request.headers.get("x-internal-token", "")
    if expected:
        if len(supplied) != len(expected) or not hmac.compare_digest(supplied, expected):
            raise HTTPException(status_code=401, detail="The application server did not authorise this request.")
        return
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1"}:
        raise HTTPException(status_code=401, detail="This API only accepts the application server.")


def require_job_id(job_id: str) -> str:
    if not job_id.startswith("job_") or len(job_id) != 20 or not all(character in "0123456789abcdef" for character in job_id[4:]):
        raise HTTPException(status_code=404, detail="Job not found.")
    return job_id


def require_topic_id(topic_id: str) -> str:
    if not topic_id or len(topic_id) > 80 or not all(character.isalnum() or character == "-" for character in topic_id):
        raise HTTPException(status_code=404, detail="Topic not found.")
    return topic_id
