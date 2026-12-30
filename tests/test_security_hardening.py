import pytest
from fastapi import HTTPException

from rbd import db, db_auth, db_tsdb
from rbd import main


def test_neo4j_driver_has_finite_connection_timeouts(monkeypatch):
    captured = {}
    monkeypatch.setattr(db, "_driver", None)
    monkeypatch.setattr(db.GraphDatabase, "driver", lambda uri, **kwargs: captured.update(uri=uri, **kwargs) or object())

    db.init("bolt://test:7687", "alice", "secret")

    assert captured["connection_timeout"] == 10
    assert captured["connection_acquisition_timeout"] == 30
    assert captured["max_connection_lifetime"] == 3600


@pytest.mark.parametrize("module", [db_auth, db_tsdb])
def test_postgres_pools_have_connect_and_query_timeouts(monkeypatch, module):
    import psycopg2.pool

    captured = {}
    pool = object()
    monkeypatch.setenv("TSDB_URL", "postgresql://localhost/test")
    monkeypatch.setattr(module, "_pool", None)
    monkeypatch.setattr(psycopg2.pool, "ThreadedConnectionPool", lambda **kwargs: captured.update(kwargs) or pool)
    if module is db_auth:
        monkeypatch.setattr(module, "ensure_schema", lambda value: None)
    else:
        monkeypatch.setattr(module, "_ensure_schema", lambda: None)

    assert module._get_pool() is pool
    assert captured["connect_timeout"] == 10
    assert "statement_timeout=30000" in captured["options"]
    assert "lock_timeout=5000" in captured["options"]


def test_optimization_internal_error_does_not_leak_details(monkeypatch):
    monkeypatch.setattr(main, "_load_graph_or_400", lambda system: {})
    monkeypatch.setattr(main, "_canvas_analysis_raw", lambda system, raw: raw)
    monkeypatch.setattr(main.engine, "optimize_allocation", lambda *args: (_ for _ in ()).throw(Exception("senha-secreta")))

    with pytest.raises(HTTPException) as exc:
        main.optimize("S", t=10.0, r_target=0.9)

    assert exc.value.status_code == 500
    assert exc.value.detail == "Erro interno do servidor."
    assert "senha-secreta" not in exc.value.detail


def test_rate_limit_uses_shared_store_and_trusted_proxy_ip(monkeypatch):
    import asyncio
    from starlette.requests import Request

    recorded = []
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setattr(db_auth, "check_auth_rate_limit", lambda *args: recorded.append(args) or False)
    scope = {
        "type": "http", "method": "POST", "path": "/auth/login", "query_string": b"",
        "scheme": "http", "server": ("test", 80), "client": ("proxy", 1234),
        "headers": [(b"host", b"test"), (b"x-real-ip", b"192.0.2.42")],
    }

    assert asyncio.run(main._rate_limited(Request(scope))) is False
    assert recorded == [("192.0.2.42", "/auth/login", 10)]

    scope["headers"] = [(b"host", b"test"), (b"x-real-ip", b"not-an-ip")]
    assert asyncio.run(main._rate_limited(Request(scope))) is False
    assert recorded[-1] == ("proxy", "/auth/login", 10)

    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    scope["headers"] = [(b"host", b"test"), (b"x-real-ip", b"192.0.2.43")]
    assert asyncio.run(main._rate_limited(Request(scope))) is False
    assert recorded[-1] == ("proxy", "/auth/login", 10)


def test_rate_limit_store_serializes_and_rejects_excess(monkeypatch):
    from contextlib import contextmanager

    class FakeCursor:
        def __init__(self, count):
            self.count = count
            self.queries = []

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, query, params=None):
            self.queries.append((query, params))

        def fetchone(self):
            return (self.count,)

    class FakeConnection:
        def __init__(self, cursor):
            self.fake_cursor = cursor

        def cursor(self):
            return self.fake_cursor

    cursor = FakeCursor(4)

    @contextmanager
    def fake_conn():
        yield FakeConnection(cursor)

    monkeypatch.setattr(db_auth, "_conn", fake_conn)
    assert db_auth.check_auth_rate_limit("192.0.2.42", "/auth/register", 5) is False
    assert any("pg_advisory_xact_lock" in query for query, _ in cursor.queries)
    assert any("INSERT INTO auth_rate_attempts" in query for query, _ in cursor.queries)

    cursor = FakeCursor(5)
    assert db_auth.check_auth_rate_limit("192.0.2.42", "/auth/register", 5) is True
    assert not any("INSERT INTO auth_rate_attempts" in query for query, _ in cursor.queries)
