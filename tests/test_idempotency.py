import asyncio

import httpx

from rbd import auth, db_auth
from rbd.main import app


def test_authenticated_mutation_requires_key_and_replays_same_response(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("JWT_SECRET", "test-secret-with-at-least-32-bytes")
    monkeypatch.setattr(db_auth, "token_is_revoked", lambda jti: False)

    stored = {}
    created = []

    def reserve(subject, key, fingerprint):
        existing = stored.get((subject, key))
        if existing is None:
            stored[(subject, key)] = {"hash": fingerprint, "response": None}
            return "new", None
        if existing["hash"] != fingerprint:
            return "conflict", None
        if existing["response"] is None:
            return "pending", None
        return "replay", existing["response"]

    def complete(subject, key, fingerprint, status, body, content_type):
        assert stored[(subject, key)]["hash"] == fingerprint
        stored[(subject, key)]["response"] = {
            "status": status, "body": body, "content_type": content_type,
        }

    monkeypatch.setattr(db_auth, "reserve_idempotency", reserve)
    monkeypatch.setattr(db_auth, "complete_idempotency", complete)
    monkeypatch.setattr("rbd.main.db.system_exists", lambda name: False)
    monkeypatch.setattr("rbd.main.db.create_system", lambda name, owner=None: created.append((name, owner)) or {"id": "sys-1", "name": name})
    token = auth.create_access_token("alice", expires_minutes=5)
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "operation-1", "Origin": "http://localhost:5173"}

    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            missing = await client.post("/systems", json={"name": "S1"}, headers={"Authorization": headers["Authorization"]})
            first = await client.post("/systems", json={"name": "S1"}, headers=headers)
            replay = await client.post("/systems", json={"name": "S1"}, headers=headers)
            mismatch = await client.post("/systems", json={"name": "S2"}, headers=headers)
        return missing, first, replay, mismatch

    missing, first, replay, mismatch = asyncio.run(request())
    assert missing.status_code == 428
    assert first.status_code == replay.status_code == 201
    assert first.json() == replay.json()
    assert replay.headers["idempotency-replayed"] == "true"
    assert mismatch.status_code == 409
    assert mismatch.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert created == [("S1", "alice")]


def test_idempotency_key_is_reused_on_cli_token_refresh(monkeypatch):
    from rbd import cli

    requests = []

    def fake_http_request(method, url, **kwargs):
        requests.append(kwargs["headers"].copy())
        return httpx.Response(401 if len(requests) == 1 else 204)

    monkeypatch.setattr(cli, "_auth_token", lambda: "old-token")
    monkeypatch.setattr(cli, "_refresh_access_token", lambda: "new-token")
    monkeypatch.setattr(httpx, "request", fake_http_request)

    response = cli._request("POST", "/systems", timeout=1, json={"name": "S1"})

    assert response.status_code == 204
    assert requests[0]["Idempotency-Key"] == requests[1]["Idempotency-Key"]
    assert requests[0]["Authorization"] == "Bearer old-token"
    assert requests[1]["Authorization"] == "Bearer new-token"


def test_cli_accepts_same_key_for_manual_retry(monkeypatch):
    from rbd import cli

    headers = []
    monkeypatch.setenv("RBD_IDEMPOTENCY_KEY", "manual-operation-1")
    monkeypatch.setattr(cli, "_auth_token", lambda: "")
    monkeypatch.setattr(httpx, "request", lambda method, url, **kwargs: headers.append(kwargs["headers"]) or httpx.Response(204))

    cli._request("PATCH", "/systems/S1/blocks/B1/ttf", timeout=1, json={"ttf": [1]})
    cli._request("PATCH", "/systems/S1/blocks/B1/ttf", timeout=1, json={"ttf": [1]})

    assert [item["Idempotency-Key"] for item in headers] == ["manual-operation-1"] * 2
