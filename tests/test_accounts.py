import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from services import accounts
from services.actor import bind_run, current_actor, set_actor


def test_password_hash_matches_only_the_same_password():
    stored = accounts.hash_password("studio-pass")
    assert accounts.verify_password("studio-pass", stored)
    assert not accounts.verify_password("other-pass", stored)
    assert not accounts.verify_password("studio-pass", "not-a-hash")


def test_shared_password_is_used_when_no_account_table_exists(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_example")
    monkeypatch.setenv("TEAM_ACCESS_PASSWORD", "studio-pass")
    seen = []

    def request(method, path, headers, json_body):
        seen.append((method, path, json_body))
        if method == "GET":
            return 404, {"code": "PGRST205", "message": "missing"}
        return 201, [{"id": "sign"}]

    assert accounts.login("Sujai", "studio-pass", request=request) == {
        "id": "",
        "username": "Sujai",
        "source": "shared",
    }
    with pytest.raises(accounts.AuthFailed) as rejected:
        accounts.login("Sujai", "wrong-pass", request=request)
    assert rejected.value.mode == "missing"


def test_existing_accounts_reject_the_shared_password(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_example")
    monkeypatch.setenv("TEAM_ACCESS_PASSWORD", "studio-pass")
    stored = accounts.hash_password("personal-pass")
    writes = []

    def request(method, path, headers, json_body):
        if method == "GET" and "limit=1" in path and "username=eq" not in path:
            return 200, [{"id": "user-1"}]
        if method == "GET" and "username=eq.sujai" in path:
            return 200, [{
                "id": "user-1",
                "username": "sujai",
                "display_name": "Sujai",
                "password_hash": stored,
                "active": True,
            }]
        if method == "POST" and path == "/rest/v1/sign_ins":
            writes.append(json_body)
            return 201, [{"id": "sign"}]
        raise AssertionError(path)

    assert accounts.login("Sujai", "personal-pass", request=request)["id"] == "user-1"
    assert writes[-1]["success"] is True
    with pytest.raises(accounts.AuthFailed) as rejected:
        accounts.login("Sujai", "studio-pass", request=request)
    assert rejected.value.mode == "ready"
    assert writes[-1]["success"] is False
    assert headers_are_not_bearer(request)


def test_inactive_account_cannot_sign_in(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_example")
    monkeypatch.setenv("TEAM_ACCESS_PASSWORD", "studio-pass")
    stored = accounts.hash_password("personal-pass")

    def request(method, path, headers, json_body):
        if method == "GET" and "username=eq" not in path:
            return 200, [{"id": "user-1"}]
        if method == "GET":
            return 200, [{
                "id": "user-1",
                "username": "sujai",
                "display_name": "Sujai",
                "password_hash": stored,
                "active": False,
            }]
        return 201, [{"id": "sign"}]

    with pytest.raises(accounts.AuthFailed):
        accounts.login("Sujai", "personal-pass", request=request)


def test_token_use_is_stored_on_the_open_run(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_example")
    monkeypatch.setenv("OPENAI_PRICE_SOL_INPUT_PER_MILLION", "2")
    monkeypatch.setenv("OPENAI_PRICE_SOL_OUTPUT_PER_MILLION", "10")
    saved = []

    def request(method, path, headers, json_body):
        saved.append(json_body)
        return 201, [{"id": "call-1"}]

    set_actor("user-1", "Sujai")
    bind_run("")
    accounts.note_usage(job_id="job_0123456789abcdef", stage="svg", model="gpt-6.2-sol", input_tokens=1000, output_tokens=500, request=request)
    assert saved == []
    bind_run("run-1")
    accounts.note_usage(job_id="job_0123456789abcdef", stage="svg", model="gpt-6.2-sol", input_tokens=1000, output_tokens=500, request=request)
    assert saved[0]["username"] == "Sujai"
    assert saved[0]["input_tokens"] == 1000
    assert saved[0]["output_tokens"] == 500
    assert saved[0]["cost_usd"] == 0.007
    assert current_actor()["username"] == "Sujai"


def test_new_account_rejects_a_short_password():
    with pytest.raises(accounts.AccountRejected):
        accounts.create_user("Sujai", "short")


def test_a_signed_in_name_can_open_activity(monkeypatch):
    monkeypatch.setenv("INTERNAL_API_TOKEN", "token")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.accounts import router

    app = FastAPI()
    app.include_router(router, prefix="/api")
    client = TestClient(app)
    response = client.get(
        "/api/accounts/activity",
        headers={"x-internal-token": "token", "x-actor-name": "Sujai"},
    )
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    missing = client.get("/api/accounts/activity", headers={"x-internal-token": "token"})
    assert missing.status_code == 401


def headers_are_not_bearer(request) -> bool:
    status = {}

    def capture(method, path, headers, json_body):
        status["authorization"] = headers.get("authorization")
        return 200, []

    accounts._select("users", "select=id&limit=1", capture)
    return "authorization" not in status or status["authorization"] is None
