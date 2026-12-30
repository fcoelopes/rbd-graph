import asyncio

import httpx
import pytest
from fastapi import FastAPI, Request

from rbd import db
from rbd.body_limit import RequestBodyLimitMiddleware
from rbd.main import app


def test_body_limit_preserves_small_request_and_rejects_large_one(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setattr(db, "system_exists", lambda name: False)
    monkeypatch.setattr(db, "create_system", lambda name, owner=None: {"id": "test-id", "name": name})

    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            normal = await client.post("/systems", json={"name": "small"})
            oversized = await client.post(
                "/systems",
                content=b"X" * (10 * 1024 * 1024 + 1),
                headers={"Content-Type": "application/json"},
            )
        return normal, oversized

    normal, oversized = asyncio.run(request())
    assert normal.status_code == 201
    assert oversized.status_code == 413
    assert oversized.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("headers", [{}, {"Content-Length": "1"}])
def test_body_limit_counts_streamed_bytes_even_without_accurate_length(headers):
    small_app = FastAPI()
    small_app.add_middleware(RequestBodyLimitMiddleware, max_bytes=16)

    @small_app.post("/echo")
    async def echo(request: Request):
        return {"size": len(await request.body())}

    async def chunks(size):
        yield b"a" * 10
        yield b"b" * (size - 10)

    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=small_app), base_url="http://test") as client:
            accepted = await client.post("/echo", content=chunks(16), headers=headers)
            rejected = await client.post("/echo", content=chunks(17), headers=headers)
        return accepted, rejected

    accepted, rejected = asyncio.run(request())
    assert accepted.status_code == 200
    assert accepted.json() == {"size": 16}
    assert rejected.status_code == 413


def test_body_limit_rejects_declared_oversize_before_reading_stream():
    async def unreachable_app(scope, receive, send):
        raise AssertionError("A aplicação não deve receber o corpo acima do limite")

    async def unread_stream():
        raise AssertionError("O corpo não deve ser lido quando Content-Length excede o limite")

    sent = []

    async def capture(message):
        sent.append(message)

    middleware = RequestBodyLimitMiddleware(unreachable_app, max_bytes=16)
    scope = {"type": "http", "method": "POST", "path": "/echo", "headers": [(b"content-length", b"17")]}
    asyncio.run(middleware(scope, unread_stream, capture))
    assert sent[0]["status"] == 413
