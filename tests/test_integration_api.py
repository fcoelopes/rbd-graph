import asyncio
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from fastapi import Response
from starlette.requests import Request

from rbd import engine
from rbd import auth
from rbd import cli
from rbd import db
from rbd.main import app, login as login_endpoint, refresh as refresh_endpoint
from rbd.main import _select_reliability_chart_blocks
from rbd.engine_sim import simulate_ram
from rbd.engine_sim import _build_block_specs
from rbd.engine_sim import _sample_lifetime_from_virtual_age
from rbd.engine_sim import _virtual_age_after_repair
from rbd.engine_sim import _downsample_empirical_cdf
from rbd.models import AuthRequest, BlockCalcResult, BlockMetrics, CalcResponse, ImportancePair, SystemMetrics
from rbd.report import generate_report_pdf
from rbd.report import _analysis_context, _color_for_availability, _ram_curves_chart, _rank_components, _semantic_label
from rbd.snapshots import normalize_snapshot, require_snapshot


def test_normalize_snapshot_accepts_legacy_aliases():
    snap = normalize_snapshot({
        "timestamp": "2026-01-01T00:00:00",
        "name": "B1",
        "t": 100.0,
        "R_t": 0.9,
        "R_equipamento": 0.8,
        "R_sistema": 0.7,
    })

    assert snap["time"] == "2026-01-01T00:00:00"
    assert snap["block"] == "B1"
    assert snap["t_analise"] == 100.0
    assert snap["R_componente"] == 0.9
    assert abs(snap["F_t"] - 0.1) < 1e-12


def test_require_snapshot_rejects_missing_required_fields():
    try:
        require_snapshot({"block": "B1", "t_analise": 10.0})
    except ValueError as exc:
        assert "R_componente" in str(exc)
    else:
        raise AssertionError("require_snapshot deveria rejeitar snapshot incompleto")


def test_api_allows_default_frontend_origin():
    client = TestClient(app)
    for origin in ["http://localhost:5173", "http://localhost:5174"]:
        response = client.options(
            "/systems",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )

        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin


def test_auth_password_hash_and_jwt_roundtrip(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-secret-with-at-least-32-bytes")

    encoded = auth.hash_password("segredo123")
    token = auth.create_access_token("alice", expires_minutes=5)

    assert auth.verify_password("segredo123", encoded)
    assert not auth.verify_password("errada", encoded)
    payload = auth.decode_access_token(token)
    assert payload["sub"] == "alice"
    assert payload["jti"]


def test_refresh_tokens_are_random_and_stored_as_hashes():
    first = auth.create_refresh_token()
    second = auth.create_refresh_token()

    assert first != second
    assert len(auth.hash_refresh_token(first)) == 64
    assert first not in auth.hash_refresh_token(first)


def test_auth_requires_strong_secret_when_enabled(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("RBD_JWT_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        auth.validate_auth_config()


def test_authenticated_user_cannot_access_another_owners_system(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("JWT_SECRET", "test-secret-with-at-least-32-bytes")
    monkeypatch.setattr("rbd.main.db_auth.token_is_revoked", lambda jti: False)
    monkeypatch.setattr("rbd.main.db.system_owned_by", lambda system, owner: False)
    token = auth.create_access_token("alice", expires_minutes=5)

    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.get(
                "/systems/segredo/canvas",
                headers={"Authorization": f"Bearer {token}"},
            )

    response = asyncio.run(request())

    assert response.status_code == 404
    assert response.json() == {"detail": "Sistema não encontrado."}


def test_security_headers_are_added_to_api_responses():
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/")

    response = asyncio.run(request())

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_auth_register_login_and_me(monkeypatch):
    users = {}

    def fake_create_user(username, password):
        if username in users:
            raise Exception("duplicate key")
        users[username] = {"username": username, "password": password, "active": True}
        return {"username": username, "active": True}

    def fake_authenticate_user(username, password):
        user = users.get(username)
        if user and user["password"] == password:
            return {"username": username, "active": True}
        return None

    monkeypatch.setenv("JWT_SECRET", "test-secret-with-at-least-32-bytes")
    monkeypatch.setattr("rbd.main.db_auth.create_user", fake_create_user)
    monkeypatch.setattr("rbd.main.db_auth.authenticate_user", fake_authenticate_user)
    monkeypatch.setattr("rbd.main.db_auth.get_user", lambda username: {"username": username, "active": True})
    monkeypatch.setattr("rbd.main.db_auth.store_refresh_token", lambda username, token_hash, expires_at: None)

    client = TestClient(app)
    created = client.post("/auth/register", json={"username": "alice", "password": "segredo123"})
    logged = client.post("/auth/login", json={"username": "alice", "password": "segredo123"})
    token = logged.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert created.status_code == 201
    assert logged.status_code == 200
    assert me.status_code == 200
    assert me.json() == {"username": "alice"}


def test_auth_refresh_rotates_cookie_and_returns_new_access_token(monkeypatch):
    stored = {}

    def fake_store(username, token_hash, expires_at):
        stored["current"] = token_hash

    def fake_rotate(old_hash, new_hash, expires_at):
        if old_hash != stored.get("current"):
            return None
        stored["current"] = new_hash
        return "alice"

    monkeypatch.setenv("JWT_SECRET", "test-secret-with-at-least-32-bytes")
    monkeypatch.setattr("rbd.main.db_auth.authenticate_user", lambda username, password: {"username": "alice"})
    monkeypatch.setattr("rbd.main.db_auth.store_refresh_token", fake_store)
    monkeypatch.setattr("rbd.main.db_auth.rotate_refresh_token", fake_rotate)

    login_response = Response()
    logged = login_endpoint(AuthRequest(username="alice", password="Password1!"), login_response)
    first_refresh = login_response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]
    request = Request({"type": "http", "method": "POST", "path": "/auth/refresh", "headers": [
        (b"cookie", f"rbd_refresh_token={first_refresh}".encode()),
    ]})
    refresh_response = Response()
    refreshed = refresh_endpoint(request, refresh_response)
    current_refresh = refresh_response.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]

    assert first_refresh
    assert refreshed.access_token != logged.access_token
    assert current_refresh != first_refresh


def test_auth_required_blocks_api_without_token(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED", "true")

    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.get("/systems")

    response = asyncio.run(request())

    assert response.status_code == 401
    assert "Token JWT" in response.text


def test_create_system_normalizes_name(monkeypatch):
    created = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda name: False)
    monkeypatch.setattr("rbd.main.db.create_system", lambda name: created.update({"name": name}) or {"id": "sys-1", "name": name})

    client = TestClient(app)
    response = client.post("/systems", json={"name": "  S1  "})

    assert response.status_code == 201
    assert response.json() == {"id": "sys-1", "name": "S1"}
    assert created == {"name": "S1"}


def test_create_system_rejects_blank_name():
    client = TestClient(app)
    response = client.post("/systems", json={"name": "   "})

    assert response.status_code == 422
    assert "Nome do sistema" in response.text


def test_update_system_preserves_id_when_renaming(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda name: name == "S1")

    def fake_update_system(name, new_name):
        captured.update({"name": name, "new_name": new_name})
        return {"id": "stable-id", "name": new_name}

    monkeypatch.setattr("rbd.main.db.update_system", fake_update_system)

    client = TestClient(app)
    response = client.patch("/systems/S1", json={"name": "S2"})

    assert response.status_code == 200
    assert response.json() == {"id": "stable-id", "name": "S2"}
    assert captured == {"name": "S1", "new_name": "S2"}


def test_system_canvas_returns_default_layout(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: {
        "version": 1,
        "nodes": [],
        "edges": [],
        "viewport": None,
    })

    client = TestClient(app)
    response = client.get("/systems/S1/canvas")

    assert response.status_code == 200
    assert response.json() == {
        "version": 1,
        "interpretation": "canvas",
        "nodes": [],
        "edges": [],
        "viewport": None,
    }


def test_delete_block_endpoint_removes_existing_block(monkeypatch):
    deleted = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: system == "S1")
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: system == "S1" and block == "B1")
    monkeypatch.setattr("rbd.main.db.delete_block", lambda system, block: deleted.update({"system": system, "block": block}))

    client = TestClient(app)
    response = client.delete("/systems/S1/blocks/B1")

    assert response.status_code == 204
    assert deleted == {"system": "S1", "block": "B1"}


def test_delete_block_endpoint_rejects_missing_block(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)

    client = TestClient(app)
    response = client.delete("/systems/S1/blocks/B1")

    assert response.status_code == 404
    assert "Bloco" in response.text


def test_delete_gate_endpoint_removes_existing_gate(monkeypatch):
    deleted = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: system == "S1")
    monkeypatch.setattr("rbd.main.db.gate_exists", lambda system, gate: system == "S1" and gate == "G1")
    monkeypatch.setattr("rbd.main.db.delete_gate", lambda system, gate: deleted.update({"system": system, "gate": gate}))

    client = TestClient(app)
    response = client.delete("/systems/S1/gates/G1")

    assert response.status_code == 204
    assert deleted == {"system": "S1", "gate": "G1"}


def test_delete_gate_query_preserves_descendant_blocks_and_gates(monkeypatch):
    captured = {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            captured["query"] = query
            captured["params"] = params

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())

    db.delete_gate("S1", "G1")

    assert "MATCH (g:Gate {name: $name, system: $system})" in captured["query"]
    assert "DETACH DELETE g" in captured["query"]
    assert "desc" not in captured["query"]
    assert "Block" not in captured["query"]
    assert "FailureMode" not in captured["query"]
    assert captured["params"] == {"name": "G1", "system": "S1"}


def test_parallel_branch_endpoint_wraps_existing_gate(monkeypatch):
    captured = {}
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: system == "S1")
    monkeypatch.setattr(
        "rbd.main.db.wrap_gate_in_parallel",
        lambda system, gate, parallel, branch: captured.update(
            system=system, gate=gate, parallel=parallel, branch=branch
        ),
    )

    response = TestClient(app).post("/systems/S1/gates/G1/parallel-branch", json={
        "parallel_gate": "PAR_01", "series_gate": "SERIE_02",
    })

    assert response.status_code == 201
    assert response.json() == {"parallel_gate": "PAR_01", "series_gate": "SERIE_02"}
    assert captured == {"system": "S1", "gate": "G1", "parallel": "PAR_01", "branch": "SERIE_02"}


def test_parallel_with_existing_gate_endpoint(monkeypatch):
    captured = {}
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: system == "S1")
    monkeypatch.setattr(
        "rbd.main.db.place_existing_gates_in_parallel",
        lambda system, gate, other, parallel: captured.update(
            system=system, gate=gate, other=other, parallel=parallel
        ),
    )

    response = TestClient(app).post("/systems/S1/gates/G1/parallel-with", json={
        "parallel_gate": "PAR_01", "other_gate": "G2",
    })

    assert response.status_code == 201
    assert response.json() == {"parallel_gate": "PAR_01", "other_gate": "G2"}
    assert captured == {"system": "S1", "gate": "G1", "other": "G2", "parallel": "PAR_01"}


def test_parallel_with_existing_gate_rejects_same_gate(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    response = TestClient(app).post("/systems/S1/gates/G1/parallel-with", json={
        "parallel_gate": "PAR_01", "other_gate": "G1",
    })
    assert response.status_code == 422


def test_parallel_branch_db_keeps_existing_gate_and_its_inputs(monkeypatch):
    statements = []

    class FakeResult:
        def __init__(self, count=0):
            self.count = count

        def single(self):
            return {"n": self.count}

        def consume(self):
            return None

    class FakeTransaction:
        def run(self, query, **params):
            statements.append((query, params))
            if "RETURN count(src) AS n" in query or "RETURN count(rel) AS n" in query:
                return FakeResult(1)
            return FakeResult()

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute_write(self, work):
            return work(FakeTransaction())

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())
    db.wrap_gate_in_parallel("S1", "G1", "PAR_01", "SERIE_02")

    query, params = statements[-1]
    assert "CREATE (src)-[:INPUT]->(parallel)" in query
    assert "CREATE (branch)-[:INPUT]->(parallel)" in query
    assert "CREATE (parallel)-[:INPUT]->(parent)" in query
    assert "DELETE old" in query
    assert "DETACH DELETE" not in query
    assert "Block" not in query
    assert params == {"system": "S1", "source": "G1", "parallel_gate": "PAR_01", "series_gate": "SERIE_02"}


def test_parallel_branch_requires_single_connected_output(monkeypatch):
    writes = []

    class FakeResult:
        def __init__(self, count):
            self.count = count

        def single(self):
            return {"n": self.count}

    class FakeTransaction:
        def run(self, query, **params):
            writes.append(query)
            if "RETURN count(src) AS n" in query:
                return FakeResult(1)
            return FakeResult(0)

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute_write(self, work):
            return work(FakeTransaction())

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())
    with pytest.raises(ValueError, match="exatamente uma saída"):
        db.wrap_gate_in_parallel("S1", "G1", "PAR_01", "SERIE_02")
    assert not any("CREATE (parallel:Gate" in query for query in writes)


def test_update_gate_endpoint_updates_type_and_k(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: system == "S1")
    monkeypatch.setattr("rbd.main.db.gate_exists", lambda system, gate: system == "S1" and gate == "G1")

    def fake_update_gate(system, gate, gate_type, k, new_name=None):
        captured.update({"system": system, "gate": gate, "type": gate_type, "k": k, "new_name": new_name})
        return {"name": new_name or gate, "type": gate_type, "k": k, "system": system}

    monkeypatch.setattr("rbd.main.db.update_gate", fake_update_gate)

    client = TestClient(app)
    response = client.patch("/systems/S1/gates/G1", json={"name": "G2", "type": "koon", "k": 2})

    assert response.status_code == 200
    assert response.json()["name"] == "G2"
    assert response.json()["k"] == 2
    assert captured == {"system": "S1", "gate": "G1", "type": "koon", "k": 2, "new_name": "G2"}


def test_changing_gate_type_recomputes_canvas_equations_without_changing_blocks(monkeypatch):
    from math import prod

    def block(name, times):
        return {
            "kind": "block", "name": name, "model_type": "non_repairable",
            "repairable": False, "ttf": times, "suspended": [],
            "feasibility": 0.5, "r_max": 1.0,
        }

    raw = {
        "root_gate": {"name": "G2", "type": "series", "k": 1},
        "gates": {
            "G": {
                "name": "G", "type": "series", "k": 1,
                "children": [
                    block("B1", [400, 500, 600, 700, 800, 900]),
                    block("B2", [700, 800, 900, 1000, 1100, 1200]),
                    block("B3", [1000, 1100, 1200, 1300, 1400, 1500]),
                ],
            },
            "G2": {
                "name": "G2", "type": "series", "k": 1,
                "children": [
                    {"kind": "gate", "name": "G"},
                    block("B4", [1600, 1700, 1800, 1900, 2000, 2100]),
                ],
            },
        },
    }
    canvas = {"nodes": [
        {"id": "gate:G", "position": {"x": 0, "y": 0},
         "data": {"entityType": "gate", "label": "G"}},
        {"id": "gate:G2", "position": {"x": 500, "y": 0},
         "data": {"entityType": "gate", "label": "G2"}},
        *[
            {"id": f"block:B{i}", "parentId": "gate:G",
             "position": {"x": i * 100, "y": 0},
             "data": {"entityType": "block", "label": f"B{i}"}}
            for i in range(1, 4)
        ],
        {"id": "block:B4", "parentId": "gate:G2",
         "position": {"x": 0, "y": 0},
         "data": {"entityType": "block", "label": "B4"}},
    ], "edges": [{"source": "gate:G", "target": "gate:G2"}]}

    monkeypatch.setattr("rbd.main._auth_required", lambda: False)
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: system == "S1")
    monkeypatch.setattr("rbd.main.db.gate_exists", lambda system, gate: system == "S1" and gate == "G")
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: raw)
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: canvas)

    def update_gate(system, gate, gate_type, k, new_name=None):
        raw["gates"][gate]["type"] = gate_type
        raw["gates"][gate]["k"] = k
        return {"name": gate, "type": gate_type, "k": k, "system": system}

    monkeypatch.setattr("rbd.main.db.update_gate", update_gate)
    client = TestClient(app)

    def summarize():
        response = client.get("/systems/S1/summary", params={"t": 400})
        assert response.status_code == 200
        result = response.json()
        gates = {gate["name"]: gate for gate in result["root"]["children"]}
        block_r = {block["name"]: block["R_t"] for gate in gates.values() for block in gate["blocks"]}
        return result, gates["G"], block_r

    series, series_gate, block_r = summarize()
    r1, r2, r3 = (block_r[f"B{i}"] for i in range(1, 4))
    assert series_gate["gate_type"] == "series"
    assert series_gate["R_t"] == pytest.approx(r1 * r2 * r3)
    assert series["R_sistema"] == pytest.approx(series_gate["R_t"] * block_r["B4"])

    response = client.patch("/systems/S1/gates/G", json={"type": "parallel", "k": 1})
    assert response.status_code == 200
    parallel, parallel_gate, parallel_block_r = summarize()
    assert parallel_block_r == pytest.approx(block_r)
    assert parallel_gate["gate_type"] == "parallel"
    assert parallel_gate["R_t"] == pytest.approx(1 - prod(1 - r for r in (r1, r2, r3)))
    assert parallel["R_sistema"] == pytest.approx(parallel_gate["R_t"] * block_r["B4"])

    response = client.patch("/systems/S1/gates/G", json={"type": "koon", "k": 2})
    assert response.status_code == 200
    koon, koon_gate, koon_block_r = summarize()
    assert koon_block_r == pytest.approx(block_r)
    assert koon_gate["gate_type"] == "koon"
    expected_koon = (
        r1 * r2 * (1 - r3) + r1 * (1 - r2) * r3
        + (1 - r1) * r2 * r3 + r1 * r2 * r3
    )
    assert koon_gate["R_t"] == pytest.approx(expected_koon)
    assert koon["R_sistema"] == pytest.approx(koon_gate["R_t"] * block_r["B4"])
    assert series_gate["R_t"] < koon_gate["R_t"] < parallel_gate["R_t"]


def test_system_canvas_save_roundtrip(monkeypatch):
    saved = {}

    def fake_save_canvas(system, canvas):
        saved["system"] = system
        saved["canvas"] = canvas

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.save_canvas", fake_save_canvas)

    payload = {
        "version": 1,
        "nodes": [{
            "id": "block:B1",
            "type": "block",
            "position": {"x": 120, "y": 80},
            "data": {"name": "B1", "entityType": "block"},
        }],
        "edges": [{
            "id": "edge:B1:G1",
            "source": "block:B1",
            "target": "gate:G1",
        }],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    }

    client = TestClient(app)
    response = client.put("/systems/S1/canvas", json=payload)

    assert response.status_code == 200
    expected = {**payload, "interpretation": "canvas"}
    assert response.json() == expected
    assert saved == {"system": "S1", "canvas": expected}


def test_system_canvas_requires_existing_system(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: False)

    client = TestClient(app)
    response = client.get("/systems/S1/canvas")

    assert response.status_code == 404
    assert "não existe" in response.text


def test_system_topology_returns_engine_graph(monkeypatch):
    raw = {
        "root_gate": {"name": "G_ROOT", "type": "series", "k": 1},
        "gates": {
            "G_ROOT": {
                "name": "G_ROOT",
                "type": "series",
                "k": 1,
                "children": [{"kind": "block", "name": "B1"}],
            },
        },
    }
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: raw)

    client = TestClient(app)
    response = client.get("/systems/S1/topology")

    assert response.status_code == 200
    assert response.json() == raw


def test_system_topology_reports_invalid_graph(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)

    def fake_load_graph(system):
        raise ValueError("Nenhum gate conectado ao sistema 'S1'.")

    monkeypatch.setattr("rbd.main.db.load_graph", fake_load_graph)

    client = TestClient(app)
    response = client.get("/systems/S1/topology")

    assert response.status_code == 400
    assert "Nenhum gate" in response.text


def test_list_blocks_route_returns_complete_block_response(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.list_blocks", lambda system: [{
        "name": "B1",
        "model_type": "non_repairable",
        "failure_process": "fitted_lifetime",
        "repair_process": "none",
        "ttf": [10.0, 20.0],
        "suspended": [],
        "repairable": False,
        "repair_times": [],
        "repair_policy": "perfect_repair",
        "repair_effectiveness_q": 0.0,
        "feasibility": 0.5,
        "r_max": 1.0,
        "custo_pmm": None,
        "codigo_bom": None,
        "system": system,
    }])

    client = TestClient(app)
    response = client.get("/systems/S1/blocks")

    assert response.status_code == 200
    assert response.json() == [{
        "name": "B1",
        "model_type": "non_repairable",
        "failure_process": "fitted_lifetime",
        "repair_process": "none",
        "ttf": [10.0, 20.0],
        "suspended": [],
        "repairable": False,
        "repair_times": [],
        "repair_policy": "perfect_repair",
        "repair_effectiveness_q": 0.0,
        "feasibility": 0.5,
        "r_max": 1.0,
        "custo_pmm": None,
        "corrective_cost": None,
        "codigo_bom": None,
        "system": "S1",
    }]


def test_append_block_ttf_route_returns_updated_block(monkeypatch):
    appended = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)

    def fake_append(system, block, ttf):
        appended.update({"system": system, "block": block, "ttf": ttf})
        return {
            "name": block,
            "model_type": "repairable_crow",
            "ttf": [10.0, 20.0, *ttf],
            "suspended": [],
            "repairable": True,
            "repair_times": [2.0, 3.0],
            "feasibility": 0.5,
            "r_max": 1.0,
            "custo_pmm": None,
            "codigo_bom": None,
            "system": system,
        }

    monkeypatch.setattr("rbd.main.db.append_block_ttf", fake_append)

    client = TestClient(app)
    response = client.patch("/systems/S1/blocks/B1/ttf", json={"ttf": [30.0, 40.0]})

    assert response.status_code == 200
    assert appended == {"system": "S1", "block": "B1", "ttf": [30.0, 40.0]}
    assert response.json()["ttf"] == [10.0, 20.0, 30.0, 40.0]
    assert response.json()["model_type"] == "repairable_crow"
    assert response.json()["failure_process"] == "crow_amsaa"
    assert response.json()["repair_process"] == "fitted_ttr"


def test_create_block_infers_replaceable_model_type(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)
    monkeypatch.setattr(
        "rbd.main.db.create_block",
        lambda *args, **kwargs: captured.update({"args": args, "kwargs": kwargs}),
    )

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "ttf": [10.0, 20.0],
        "repair_times": [1.0, 2.0],
    })

    assert response.status_code == 201
    assert response.json()["model_type"] == "replaceable"
    assert response.json()["failure_process"] == "fitted_lifetime"
    assert response.json()["repair_process"] == "fitted_ttr"
    assert captured["args"][-1] == "replaceable"
    assert captured["args"][6:10] == ("fitted_lifetime", "fitted_ttr", "perfect_repair", 0.0)


def test_create_block_persists_explicit_failure_and_repair_process(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)
    monkeypatch.setattr(
        "rbd.main.db.create_block",
        lambda *args, **kwargs: captured.update({"args": args, "kwargs": kwargs}),
    )

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "model_type": "replaceable",
        "failure_process": "fitted_lifetime",
        "repair_process": "fixed_mttr",
        "ttf": [10.0, 20.0],
        "repair_times": [2.0],
    })

    assert response.status_code == 201
    assert response.json()["failure_process"] == "fitted_lifetime"
    assert response.json()["repair_process"] == "fixed_mttr"
    assert captured["args"][6:8] == ("fitted_lifetime", "fixed_mttr")


def test_create_block_rejects_invalid_repair_effectiveness_q(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "ttf": [10.0, 20.0],
        "repair_times": [1.0, 2.0],
        "repair_effectiveness_q": 1.5,
    })

    assert response.status_code == 422
    assert "repair_effectiveness_q" in response.text


def test_create_block_rejects_incompatible_failure_process(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "model_type": "repairable_crow",
        "failure_process": "fitted_lifetime",
        "ttf": [10.0, 20.0],
        "repair_times": [1.0, 2.0],
    })

    assert response.status_code == 422
    assert "failure_process=crow_amsaa" in response.text


def test_create_block_rejects_repair_process_on_non_repairable(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "model_type": "non_repairable",
        "failure_process": "fitted_lifetime",
        "repair_process": "fixed_mttr",
        "ttf": [10.0, 20.0],
        "repair_times": [1.0],
    })

    assert response.status_code == 422
    assert "repair_process=none" in response.text


def test_create_block_rejects_kijima_without_repair_process(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "model_type": "non_repairable",
        "failure_process": "fitted_lifetime",
        "repair_process": "none",
        "repair_policy": "imperfect_kijima_i",
        "repair_effectiveness_q": 0.5,
        "ttf": [10.0, 20.0],
    })

    assert response.status_code == 422
    assert "repair_process=none" in response.text


def test_create_block_accepts_explicit_kijima_policy(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)
    monkeypatch.setattr(
        "rbd.main.db.create_block",
        lambda *args, **kwargs: captured.update({"args": args, "kwargs": kwargs}),
    )

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "ttf": [10.0, 20.0],
        "repair_times": [1.0, 2.0],
        "repair_policy": "imperfect_kijima_i",
        "repair_effectiveness_q": 0.35,
    })

    assert response.status_code == 201
    assert response.json()["repair_policy"] == "imperfect_kijima_i"
    assert response.json()["repair_effectiveness_q"] == 0.35
    assert captured["args"][8:10] == ("imperfect_kijima_i", 0.35)


def test_create_block_accepts_repairable_failure_modes_contract(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)
    monkeypatch.setattr(
        "rbd.main.db.create_block",
        lambda *args, **kwargs: captured.update({"args": args, "kwargs": kwargs}),
    )

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "model_type": "repairable_failure_modes",
        "failure_process": "competing_modes",
        "repair_process": "fixed_mttr",
        "repair_times": [4.0],
        "repair_policy": "perfect_repair",
    })

    assert response.status_code == 201
    assert response.json()["model_type"] == "repairable_failure_modes"
    assert response.json()["failure_process"] == "competing_modes"
    assert response.json()["repair_process"] == "fixed_mttr"
    assert captured["args"][6:8] == ("competing_modes", "fixed_mttr")


def test_create_block_rejects_repairable_failure_modes_without_repair(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: False)

    client = TestClient(app)
    response = client.post("/systems/S1/blocks", json={
        "name": "B1",
        "model_type": "repairable_failure_modes",
        "failure_process": "competing_modes",
        "repair_process": "none",
    })

    assert response.status_code == 422
    assert "exige processo de reparo" in response.text


def test_create_failure_mode_preserves_repairable_failure_modes(monkeypatch):
    captured = {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            captured["query"] = query
            captured["params"] = params

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())

    db.create_failure_mode("S1", "B1", "Modo_A", [10.0, 20.0])

    assert "repairable_failure_modes" in captured["query"]
    assert "b.failure_process = 'competing_modes'" in captured["query"]
    assert captured["params"]["name"] == "Modo_A"


def test_delete_system_archives_graph_and_frees_original_name(monkeypatch):
    captured = {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            captured["query"] = query
            captured["params"] = params

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())

    db.delete_system("S1")

    assert "fm:FailureMode" in captured["query"]
    assert "sn:Snapshot" in captured["query"]
    assert "DETACH DELETE" not in captured["query"]
    assert "archived_name" in captured["query"]
    assert "s.name          = archived_name" in captured["query"]
    assert "b.system          = archived_name" in captured["query"]
    assert "fm.system          = archived_name" in captured["query"]
    assert captured["params"]["name"] == "S1"


def test_system_queries_only_consider_active_systems(monkeypatch):
    captured = []

    class FakeResult:
        def __iter__(self):
            return iter([])

        def single(self):
            return {"id": "sys-1", "name": "S1", "n": 0}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            captured.append((query, params))
            return FakeResult()

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())

    db.create_system("S1")
    db.list_systems()
    assert db.system_exists("S1") is False

    create_query, create_params = captured[0]
    list_query, _ = captured[1]
    exists_query, exists_params = captured[2]

    assert "active:     true" in create_query
    assert "OPTIONAL MATCH (stale:System" in create_query
    assert "coalesce(node.active, false) = false" in create_query
    assert "stale.name          = $name + '__archived__'" in create_query
    assert create_params["name"] == "S1"
    assert "coalesce(s.active, true) = true" in list_query
    assert "coalesce(s.active, true) = true" in exists_query
    assert exists_params["name"] == "S1"


def test_authenticated_system_queries_require_matching_owner(monkeypatch):
    captured = []

    class FakeResult:
        def __init__(self, rows):
            self.rows = rows

        def __iter__(self):
            return iter(self.rows)

        def single(self):
            return self.rows[0]

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            captured.append((query, params))
            if "RETURN count(sys) AS n" in query:
                owner = {"OWNED": "alice", "LEGACY": None, "FOREIGN": "bob"}[params["name"]]
                return FakeResult([{"n": int(owner == params["owner"])}])
            systems = [
                {"id": "1", "name": "OWNED", "owner": "alice"},
                {"id": "2", "name": "LEGACY", "owner": None},
                {"id": "3", "name": "FOREIGN", "owner": "bob"},
            ]
            rows = [{"id": item["id"], "name": item["name"]} for item in systems
                    if params["owner"] is None or item["owner"] == params["owner"]]
            return FakeResult(rows)

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())

    assert db.list_systems("alice") == [{"id": "1", "name": "OWNED"}]
    assert db.system_owned_by("OWNED", "alice") is True
    assert db.system_owned_by("LEGACY", "alice") is False
    assert db.system_owned_by("FOREIGN", "alice") is False
    assert len(db.list_systems()) == 3

    list_query, list_params = captured[0]
    owned_query, owned_params = captured[1]
    assert "($owner IS NULL OR s.owner = $owner)" in list_query
    assert "s.owner IS NULL" not in list_query
    assert list_params["owner"] == "alice"
    assert "AND sys.owner = $owner" in owned_query
    assert "sys.owner IS NULL" not in owned_query
    assert owned_params == {"name": "OWNED", "owner": "alice"}


def test_graph_expansion_rejects_legacy_or_foreign_child(monkeypatch):
    root = {"root_gate": {"name": "G", "type": "OR", "k": 1},
            "gates": {"G": {"name": "G", "type": "OR", "k": 1,
                            "children": [{"kind": "system", "name": "CHILD"}]}}}
    child = {"root_gate": {"name": "C", "type": "OR", "k": 1},
             "gates": {"C": {"name": "C", "type": "OR", "k": 1, "children": []}}}
    owners = {"ROOT": "alice", "CHILD": None}
    loaded = []
    queries = []

    class FakeResult:
        def __init__(self, count):
            self.count = count

        def single(self):
            return {"n": self.count}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            queries.append(query)
            parent_owner = owners[params["parent"]]
            child_owner = owners[params["child"]]
            return FakeResult(int(parent_owner is None or child_owner == parent_owner))

    def fake_load_single(session, name):
        loaded.append(name)
        return root if name == "ROOT" else child

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())
    monkeypatch.setattr("rbd.db._load_single", fake_load_single)

    for child_owner in (None, "bob"):
        owners["CHILD"] = child_owner
        loaded.clear()
        with pytest.raises(ValueError, match="não pertence ao proprietário"):
            db.load_graph("ROOT")
        assert loaded == ["ROOT"]

    owners["CHILD"] = "alice"
    loaded.clear()
    assert "CHILD/C" in db.load_graph("ROOT")["gates"]
    assert loaded == ["ROOT", "CHILD"]
    assert "child.owner = parent.owner" in queries[-1]


def test_block_append_ttf_cli_calls_patch_endpoint(monkeypatch):
    captured = {}

    def fake_req(method, path, **kwargs):
        captured.update({"method": method, "path": path, "json": kwargs["json"]})
        return {"ttf": [10.0, 20.0, 30.0], "repairable": True}

    monkeypatch.setattr("rbd.cli._req", fake_req)

    cli.block_append_ttf("B1", system="S1", ttf="20,30")

    assert captured == {
        "method": "PATCH",
        "path": "/systems/S1/blocks/B1/ttf",
        "json": {"ttf": [20.0, 30.0]},
    }


def test_block_add_cli_accepts_explicit_processes_and_tbf_ttr_aliases(monkeypatch):
    captured = {}

    def fake_req(method, path, **kwargs):
        captured.update({"method": method, "path": path, "json": kwargs["json"]})
        return {"name": "B1"}

    monkeypatch.setattr("rbd.cli._req", fake_req)
    monkeypatch.setattr("rbd.cli.typer.confirm", lambda *args, **kwargs: True)

    cli.block_add(
        "B1",
        system="S1",
        model_type="repairable_crow",
        failure_process="crow_amsaa",
        repair_process="fitted_ttr",
        ttf=None,
        tbf="10,20,30",
        suspended=None,
        repairable=False,
        repair_times=None,
        ttr="1,2,3",
        repair_policy="perfect_repair",
        repair_effectiveness_q=None,
        feasibility=0.5,
        r_max=1.0,
        custo_pmm=None,
        codigo_bom=None,
    )

    assert captured["method"] == "POST"
    assert captured["path"] == "/systems/S1/blocks"
    assert captured["json"]["failure_process"] == "crow_amsaa"
    assert captured["json"]["repair_process"] == "fitted_ttr"
    assert captured["json"]["ttf"] == [10.0, 20.0, 30.0]
    assert captured["json"]["repair_times"] == [1.0, 2.0, 3.0]
    assert captured["json"]["repairable"] is True


def test_block_add_cli_rejects_duplicate_ttf_aliases(monkeypatch):
    monkeypatch.setattr("rbd.cli._req", lambda *args, **kwargs: None)

    with pytest.raises(cli.typer.Exit):
        cli.block_add(
            "B1",
            system="S1",
            model_type=None,
            failure_process=None,
            repair_process=None,
            ttf="10,20",
            tbf="10,20",
            suspended=None,
            repairable=False,
            repair_times=None,
            ttr=None,
            repair_policy="perfect_repair",
            repair_effectiveness_q=None,
            feasibility=0.5,
            r_max=1.0,
            custo_pmm=None,
            codigo_bom=None,
        )


def test_block_add_cli_warns_repair_times_without_model(monkeypatch, capsys):
    captured = {}

    def fake_req(method, path, **kwargs):
        captured.update({"json": kwargs["json"]})
        return {"name": "B1"}

    monkeypatch.setattr("rbd.cli._req", fake_req)

    cli.block_add(
        "B1",
        system="S1",
        model_type=None,
        failure_process=None,
        repair_process=None,
        ttf="10,20",
        tbf=None,
        suspended=None,
        repairable=False,
        repair_times="1,2",
        ttr=None,
        repair_policy="perfect_repair",
        repair_effectiveness_q=None,
        feasibility=0.5,
        r_max=1.0,
        custo_pmm=None,
        codigo_bom=None,
    )

    captured_out = capsys.readouterr()
    assert "interpretado como --model replaceable" in captured_out.out
    assert captured["json"]["repair_times"] == [1.0, 2.0]


def test_block_add_cli_rejects_non_repairable_with_ttr(monkeypatch):
    monkeypatch.setattr("rbd.cli._req", lambda *args, **kwargs: None)

    with pytest.raises(cli.typer.Exit):
        cli.block_add(
            "B1",
            system="S1",
            model_type="non_repairable",
            failure_process=None,
            repair_process=None,
            ttf="10,20",
            tbf=None,
            suspended=None,
            repairable=False,
            repair_times="1",
            ttr=None,
            repair_policy="perfect_repair",
            repair_effectiveness_q=None,
            feasibility=0.5,
            r_max=1.0,
            custo_pmm=None,
            codigo_bom=None,
        )


def test_block_add_cli_rejects_repair_policy_without_repair(monkeypatch):
    monkeypatch.setattr("rbd.cli._req", lambda *args, **kwargs: None)

    with pytest.raises(cli.typer.Exit):
        cli.block_add(
            "B1",
            system="S1",
            model_type="non_repairable",
            failure_process=None,
            repair_process=None,
            ttf="10,20",
            tbf=None,
            suspended=None,
            repairable=False,
            repair_times=None,
            ttr=None,
            repair_policy="minimal_repair",
            repair_effectiveness_q=None,
            feasibility=0.5,
            r_max=1.0,
            custo_pmm=None,
            codigo_bom=None,
        )


def test_repairable_block_recalculates_crow_amsaa_after_new_ttf():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Motor",
                        "ttf": [3200.0, 2800.0, 2400.0],
                        "suspended": [],
                        "repairable": True,
                        "repair_times": [12.0, 10.0, 14.0],
                        "feasibility": 0.5,
                        "r_max": 1.0,
                    }
                ],
            }
        },
    }

    before_result = engine.calc("S1", raw, t=1000.0)
    before = before_result.blocks_r[0].metrics.beta

    assert before_result.blocks_r[0].failure_process == "crow_amsaa"
    assert before_result.blocks_r[0].repair_process == "fitted_ttr"

    raw["gates"]["G_ROOT"]["children"][0]["ttf"].append(1200.0)
    after = engine.calc("S1", raw, t=1000.0).blocks_r[0].metrics.beta

    assert after != before


def test_calc_respects_persisted_failure_and_repair_processes():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "B1",
                        "model_type": "replaceable",
                        "failure_process": "fitted_lifetime",
                        "repair_process": "fixed_mttr",
                        "repairable": False,
                        "ttf": [100.0, 120.0, 140.0],
                        "repair_times": [2.0],
                        "feasibility": 0.5,
                        "r_max": 1.0,
                    },
                ],
            },
        },
    }

    result = engine.calc("S1", raw, t=50.0)

    assert result.blocks_nr[0].failure_process == "fitted_lifetime"
    assert result.blocks_nr[0].repair_process == "fixed_mttr"


def test_block_history_fallback_returns_canonical_snapshot(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db_tsdb.load_series", lambda system, block, limit=100: None)
    monkeypatch.setattr("rbd.main.db.list_snapshots", lambda system, block: [{
        "time": "2026-01-01T00:00:00",
        "block": block,
        "t_analise": 100.0,
        "bx": 10.0,
        "R_componente": 0.9,
        "R_equipamento": 0.8,
        "R_sistema": 0.7,
        "F_t": 0.1,
        "mttf": 123.0,
        "bx_life": 45.0,
        "hazard_t": 0.01,
        "birnbaum_importance": 0.2,
        "criticality_importance": 0.3,
        "beta_crow": None,
        "dist": "Exponential",
        "ad_warn": False,
        "bayesian": False,
    }])

    client = TestClient(app)
    response = client.get("/systems/S1/blocks/B1/history")

    assert response.status_code == 200
    body = response.json()
    assert body[0]["block"] == "B1"
    assert body[0]["R_componente"] == 0.9
    assert body[0]["t_analise"] == 100.0


def test_block_bocpd_accepts_beta_crow_metric(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db_tsdb.load_series", lambda system, block: [
        {"block": block, "beta_crow": 1.05},
        {"block": block, "beta_crow": 1.08},
        {"block": block, "beta_crow": 1.62},
        {"block": block, "beta_crow": 1.70},
    ])

    client = TestClient(app)
    response = client.get(
        "/systems/S1/blocks/Motor/bocpd",
        params={"metric": "beta_crow", "hazard_lambda": 3},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["metric"] == "beta_crow"
    assert body["n_points"] == 4


def test_block_bocpd_accepts_persisted_ttf_metric(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Motor",
                        "ttf": [3200.0, 2800.0, 2400.0, 900.0, 750.0],
                        "repairable": True,
                        "repair_times": [8.0, 9.0, 10.0],
                    },
                ],
            },
        },
    })

    client = TestClient(app)
    response = client.get(
        "/systems/S1/blocks/Motor/bocpd",
        params={"metric": "ttf", "hazard_lambda": 3},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["metric"] == "ttf"
    assert body["n_points"] == 5


def test_calc_route_persists_snapshots_and_prior_updates(monkeypatch):
    saved_neo4j = []
    saved_tsdb = []
    saved_priors = []

    result = CalcResponse(
        system="S1",
        t=100.0,
        R=0.9,
        F=0.1,
        blocks_nr=[
            BlockCalcResult(
                name="B1",
                dist="Exponential",
                R_t=0.9,
                aicc_table=[],
                ad_warn=False,
                metrics=BlockMetrics(
                    mttf=1000.0,
                    bx_life=100.0,
                    bx=10.0,
                    hazard_t=0.001,
                    # Legacy scalar metrics describe the primary basis; snapshots
                    # must use the explicit reliability importance pair.
                    birnbaum_importance=0.2,
                    criticality_importance=0.3,
                    reliability_importance=ImportancePair(birnbaum=1.0, criticality=0.9),
                    availability_importance=ImportancePair(birnbaum=0.2, criticality=0.3),
                    R_equipamento=0.9,
                    R_sistema=0.9,
                ),
            )
        ],
        metrics=SystemMetrics(metric_type="reliability", value=0.9),
    )
    result._prior_updates = [{"block": "B1", "mode": "M1", "prior": {"dist_type": "exponential"}}]

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: {"mock": True})
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: {})
    monkeypatch.setattr("rbd.main.engine.calc", lambda *args, **kwargs: result)
    monkeypatch.setattr("rbd.main.db.save_snapshots", lambda system, data: saved_neo4j.extend(data))
    monkeypatch.setattr("rbd.main.db_tsdb.save_snapshots", lambda system, data: saved_tsdb.extend(data))
    monkeypatch.setattr(
        "rbd.main.db.save_prior",
        lambda system, block, mode, prior: saved_priors.append((system, block, mode, prior)),
    )

    client = TestClient(app)
    response = client.get("/systems/S1/calc", params={"t": 100.0})

    assert response.status_code == 200
    assert saved_neo4j[0]["block"] == "B1"
    assert saved_neo4j[0]["R_componente"] == 0.9
    assert saved_neo4j[0]["birnbaum_importance"] == 1.0
    assert saved_neo4j[0]["criticality_importance"] == 0.9
    assert saved_tsdb == saved_neo4j
    assert saved_priors == [("S1", "B1", "M1", {"dist_type": "exponential"})]


def test_calc_route_accepts_tempo_alias(monkeypatch):
    captured = {}

    result = CalcResponse(
        system="S1",
        t=250.0,
        R=0.8,
        F=0.2,
        blocks_nr=[],
        metrics=SystemMetrics(metric_type="reliability", value=0.8),
    )

    def fake_calc(system, raw, t, **kwargs):
        captured["args"] = (system, raw, t)
        captured["kwargs"] = kwargs
        return result

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: {"mock": True})
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: {})
    monkeypatch.setattr("rbd.main.engine.calc", fake_calc)

    client = TestClient(app)
    response = client.get("/systems/S1/calc", params={"tempo": 250.0, "bx": 5.0})

    assert response.status_code == 200
    assert response.json()["t"] == 250.0
    assert captured["args"] == ("S1", {"mock": True}, 250.0)
    assert captured["kwargs"]["bx"] == 5.0


def test_update_block_route_replaces_block_values(monkeypatch):
    captured = {}

    payload = {
        "model_type": "repairable_crow",
        "failure_process": "crow_amsaa",
        "repair_process": "fitted_ttr",
        "repairable": True,
        "ttf": [5200.0, 4800.0, 4400.0],
        "suspended": [],
        "repair_times": [8.0, 12.0],
        "repair_policy": "perfect_repair",
        "repair_effectiveness_q": 0.0,
        "feasibility": 0.4,
        "r_max": 0.99,
        "custo_pmm": 8500.0,
        "codigo_bom": "BOM-1",
    }
    updated = {"name": "Bomba", "system": "S1", **payload}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr(
        "rbd.main.db.update_block",
        lambda system, block, data: captured.update({"system": system, "block": block, "data": data}) or updated,
    )

    client = TestClient(app)
    response = client.patch("/systems/S1/blocks/Bomba", json=payload)

    assert response.status_code == 200
    assert response.json()["name"] == "Bomba"
    assert response.json()["ttf"] == [5200.0, 4800.0, 4400.0]
    assert captured["system"] == "S1"
    assert captured["block"] == "Bomba"
    assert captured["data"]["repair_times"] == [8.0, 12.0]


def test_summary_route_accepts_repairable_crow_system(monkeypatch):
    raw = {
        "root_gate": {"name": "G", "type": "series", "k": 1},
        "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
            {"kind": "block", "name": "Bomba",
             "model_type": "repairable_crow",
             "failure_process": "crow_amsaa",
             "repair_process": "fitted_ttr",
             "repairable": True,
             "ttf": [5200, 4800, 4400, 4100, 3800, 3500],
             "repair_times": [8, 12, 10, 6, 14, 9],
             "feasibility": 0.5, "r_max": 1.0},
        ]}},
    }

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: raw)
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: {})

    client = TestClient(app)
    response = client.get("/systems/S1/summary", params={"t": 3860})

    assert response.status_code == 200
    body = response.json()
    assert body["system"] == "S1"
    assert body["R_sistema"] > 0
    assert body["root"]["blocks"][0]["model_type"] == "repairable_crow"


def test_report_pdf_allows_arinc_note_for_repairable_system():
    pdf = generate_report_pdf(
        system_name="VAL_C2_Motor",
        t=1250.0,
        svg_str="<svg width='10' height='10' xmlns='http://www.w3.org/2000/svg'></svg>",
        metrics={
            "Motor_15kW": {
                "R_t": 0.99,
                "mttf": 1000.0,
                "dist_str": "NHPP β=1.20",
                "repairable": True,
                "availability": 0.99,
                "ib": 1.0,
                "ci": 1.0,
            }
        },
        R_sys=0.99,
        arinc_data={
            "error": "ARINC-IC só disponível para sistemas não reparáveis.",
            "mtbf_system_req": 800.0,
            "feasibility_threshold": 0.75,
        },
    )

    assert pdf.startswith(b"%PDF")


def test_report_context_prefers_ram_availability_when_sim_data_exists():
    context = _analysis_context(
        {"B1": {"repairable": False, "R_t": 0.9}},
        sim_data={"A_mean": 0.99},
    )

    assert context["kind"] == "ram"
    assert context["metric_symbol"] == "A_sim"
    assert context["color_metric"] == "availability"


def test_report_availability_color_thresholds_are_stricter_than_reliability():
    assert _color_for_availability(0.996).hexval() == "0x2d9e5f"
    assert _color_for_availability(0.990).hexval() == "0xd4920a"
    assert _color_for_availability(0.970).hexval() == "0xc0392b"


def test_report_ranks_components_by_criticality_then_unavailability():
    ranked = _rank_components({
        "A": {"ci": 0.10, "R_t": 0.99},
        "B": {"ci": 0.30, "R_t": 0.95},
        "C": {"ci": 0.30, "R_t": 0.80},
    })

    assert [name for name, _ in ranked] == ["C", "B", "A"]


def test_report_route_selects_reliability_curves_by_criticality():
    class FakeBlock:
        def __init__(self, name, r):
            self.name = name
            self._r = r

        def R(self, t):
            return self._r

    selected = _select_reliability_chart_blocks(
        [FakeBlock("Worst_R", 0.20), FakeBlock("High_CI", 0.95), FakeBlock("Mid", 0.70)],
        {
            "Worst_R": {"ci": 0.01},
            "High_CI": {"ci": 0.90},
            "Mid": {"ci": 0.10},
        },
        horizon=1000.0,
        limit=2,
    )

    assert [b.name for b in selected] == ["High_CI", "Mid"]


def test_report_semantic_label_includes_failure_and_repair_processes():
    label = _semantic_label({
        "model_type": "replaceable",
        "failure_process": "fitted_lifetime",
        "repair_process": "fixed_mttr",
    })

    assert "replaceable" in label
    assert "falha: fitted lifetime" in label
    assert "reparo: fixed mttr" in label


def test_report_ram_curves_chart_is_generated_for_complete_series():
    chart = _ram_curves_chart({
        "t_points": [0.0, 1.0, 2.0],
        "R_mean": [1.0, 0.9, 0.8],
        "R_p_lo": [1.0, 0.8, 0.7],
        "R_p_hi": [1.0, 0.95, 0.9],
        "A_mean_curve": [1.0, 0.99, 0.98],
        "A_p_lo_curve": [1.0, 0.98, 0.97],
        "A_p_hi_curve": [1.0, 0.995, 0.99],
    }, max_width=400)

    assert chart is not None


def test_report_pdf_includes_ram_analysis_when_sim_data_is_available():
    pdf = generate_report_pdf(
        system_name="VAL_RAM",
        t=1000.0,
        svg_str="<svg width='10' height='10' xmlns='http://www.w3.org/2000/svg'></svg>",
        metrics={
            "Bomba_A": {
                "R_t": 0.97,
                "mttf": 10000.0,
                "dist_str": "Exponential lambda=1e-4",
                "repairable": False,
                "ib": 1.0,
                "ci": 0.03,
                "feasibility": 0.2,
            }
        },
        R_sys=0.97,
        reliability_chart_data={
            "t_points": [0.0, 500.0, 1000.0],
            "system": [1.0, 0.98, 0.97],
            "components": [
                {"name": "Bomba_A", "values": [1.0, 0.985, 0.97]},
            ],
        },
        sim_data={
            "system": "VAL_RAM",
            "T_missao": 2000.0,
            "n_sim": 100,
            "n_workers": 1,
            "elapsed_s": 0.1,
            "confidence": 0.90,
            "A_mean": 0.992,
            "A_p_lo": 0.989,
            "A_p_hi": 0.995,
            "ENF_system": 1.2,
            "enf_individual": 1.4,
            "MTTR_sim": 8.5,
            "t_points": [0.0, 500.0, 1000.0, 1500.0, 2000.0],
            "R_mean": [1.0, 0.98, 0.95, 0.93, 0.90],
            "R_p_lo": [1.0, 0.97, 0.94, 0.91, 0.88],
            "R_p_hi": [1.0, 0.99, 0.96, 0.95, 0.92],
            "A_mean_curve": [1.0, 0.996, 0.994, 0.993, 0.992],
            "A_p_lo_curve": [1.0, 0.994, 0.992, 0.990, 0.989],
            "A_p_hi_curve": [1.0, 0.998, 0.996, 0.996, 0.995],
            "M_cdf_times": [1.0, 4.0, 8.0, 12.0],
            "M_cdf_values": [0.25, 0.50, 0.80, 0.95],
            "blocks": [
                {
                    "name": "Bomba_A",
                    "availability_mean": 0.996,
                    "mttf_sim": 9000.0,
                    "mttf_analytic": 10000.0,
                    "mttf_delta_pct": 10.0,
                    "enf": 0.2,
                    "downtime_contrib_pct": 4.0,
                }
            ],
            "method_note": "MCS RAM Fase 1.",
        },
    )

    assert pdf.startswith(b"%PDF")


def test_report_route_reuses_ram_simulation_parameters(monkeypatch):
    captured = {}
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    metrics = {
        "Bomba_A": {
            "R_t": 0.99,
            "mttf": 1000.0,
            "dist_str": "NHPP beta=1.20",
            "repairable": True,
            "availability": 0.99,
            "ib": 1.0,
            "ci": 1.0,
        }
    }

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: {"mock": True})
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: {})
    monkeypatch.setattr("rbd.diagram.collect_diagram_metrics", lambda raw, t: (metrics, 0.99))
    monkeypatch.setattr("rbd.diagram.generate_rbd_svg", lambda *args, **kwargs: "<svg></svg>")
    monkeypatch.setattr("rbd.diagram.generate_rbd_detail_svgs", lambda *args, **kwargs: [])
    monkeypatch.setattr("rbd.engine.summary", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError()))

    def fake_simulate(system, raw, **kwargs):
        captured["simulation"] = kwargs
        return {"A_mean": 0.99}

    def fake_pdf(**kwargs):
        captured["sim_data"] = kwargs["sim_data"]
        return b"%PDF-1.4\n%%EOF"

    monkeypatch.setattr("rbd.engine_sim.simulate_ram", fake_simulate)
    monkeypatch.setattr("rbd.report.generate_report_pdf", fake_pdf)

    response = TestClient(app).get("/systems/VAL_RAM/report", params={
        "t": 1000,
        "T_missao": 8760,
        "n_sim": 1200,
        "n_points": 60,
        "confidence": 0.95,
        "n_workers": 2,
        "seed": 42,
    })

    assert response.status_code == 200
    assert captured["simulation"] == {
        "T_missao": 8760.0,
        "n_sim": 1200,
        "n_points": 60,
        "confidence": 0.95,
        "n_workers": 2,
        "seed": 42,
    }
    assert captured["sim_data"] == {"A_mean": 0.99}


def test_report_route_does_not_fail_when_arinc_ic_is_not_applicable(monkeypatch):
    captured = {}

    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: {"mock": True})
    monkeypatch.setattr("rbd.main.db.get_canvas", lambda system: {})
    monkeypatch.setattr(
        "rbd.diagram.collect_diagram_metrics",
        lambda raw, t: (
            {
                "Motor_15kW": {
                    "R_t": 0.99,
                    "mttf": 1000.0,
                    "dist_str": "NHPP β=1.20",
                    "repairable": True,
                    "availability": 0.99,
                    "ib": 1.0,
                    "ci": 1.0,
                }
            },
            0.99,
        ),
    )
    monkeypatch.setattr("rbd.diagram.generate_rbd_svg", lambda *args, **kwargs: "<svg></svg>")
    monkeypatch.setattr("rbd.engine.summary", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(
        "rbd.main.engine.arinc_ic_allocation",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            ValueError("ARINC-IC só disponível para sistemas não reparáveis.")
        ),
    )

    def fake_pdf(**kwargs):
        captured.update(kwargs)
        return b"%PDF-1.4\n%%EOF"

    monkeypatch.setattr("rbd.report.generate_report_pdf", fake_pdf)

    client = TestClient(app)
    response = client.get("/systems/VAL_C2_Motor/report", params={"t": 1250, "mtbf_target": 800})

    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")
    assert captured["arinc_data"]["error"] == "ARINC-IC só disponível para sistemas não reparáveis."
    assert captured["arinc_data"]["mtbf_system_req"] == 800.0


def test_simulate_ram_parallel_workers_accept_nested_topology():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Filtro",
                        "repairable": False,
                        "ttf": [18000, 21000, 16500],
                        "repair_times": [4, 6, 5],
                        "feasibility": 0.15,
                        "r_max": 0.99,
                    },
                    {"kind": "gate", "name": "G_BOMBAS"},
                ],
            },
            "G_BOMBAS": {
                "type": "parallel",
                "children": [
                    {
                        "kind": "block",
                        "name": "Bomba_A",
                        "repairable": False,
                        "ttf": [4200, 3800, 5100],
                        "repair_times": [8, 12, 10],
                        "feasibility": 0.55,
                        "r_max": 0.99,
                    },
                    {
                        "kind": "block",
                        "name": "Bomba_B",
                        "repairable": False,
                        "ttf": [5500, 6200, 4900],
                        "repair_times": [8, 12, 10],
                        "feasibility": 0.55,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "SimParallel",
        raw,
        T_missao=100.0,
        n_sim=4,
        n_points=2,
        n_workers=2,
        seed=123,
    )

    assert result["system"] == "SimParallel"
    assert result["n_workers"] == 2
    assert len(result["blocks"]) == 3
    assert all("availability_mean" in block for block in result["blocks"])


def test_simulate_ram_accepts_repairable_nonrepairable_mix():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Sensor_NR",
                        "repairable": False,
                        "ttf": [900, 1000, 1100, 950, 1050],
                        "repair_times": [2, 3, 2.5],
                        "feasibility": 0.2,
                        "r_max": 0.99,
                    },
                    {
                        "kind": "block",
                        "name": "Motor_R",
                        "repairable": True,
                        "ttf": [300, 350, 420, 500, 620],
                        "repair_times": [8, 9, 10, 9],
                        "feasibility": 0.4,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "MixedRAM",
        raw,
        T_missao=50.0,
        n_sim=8,
        n_points=2,
        n_workers=1,
        seed=321,
    )

    assert result["system"] == "MixedRAM"
    assert [block["name"] for block in result["blocks"]] == ["Sensor_NR", "Motor_R"]
    assert all(block["mttf_analytic"] > 0 for block in result["blocks"])


def test_simulate_ram_uses_null_delta_when_block_has_no_simulated_failures():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Muito_Confiavel",
                        "repairable": False,
                        "ttf": [1_000_000, 1_100_000, 900_000],
                        "repair_times": [1, 1, 1],
                        "feasibility": 0.1,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "NoFailures",
        raw,
        T_missao=1.0,
        n_sim=4,
        n_points=2,
        n_workers=1,
        seed=123,
    )

    block = result["blocks"][0]
    assert block["mttf_sim"] is None
    assert block["mttf_delta_pct"] is None


def test_simulate_ram_reliability_latches_failures_between_checkpoints():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Falha_Rapida_Reparo_Curto",
                        "repairable": False,
                        "ttf": [0.8, 1.0, 1.2, 0.9, 1.1],
                        "repair_times": [0.001, 0.0012, 0.0008],
                        "feasibility": 0.1,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "LatchedReliability",
        raw,
        T_missao=10.0,
        n_sim=200,
        n_points=1,
        n_workers=1,
        seed=123,
    )

    assert result["R_mean"][-1] < 0.2
    assert result["A_mean_curve"][-1] > 0.99


def test_simulate_ram_notes_mttr_fallback_when_repair_times_are_missing():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Sem_TTR",
                        "model_type": "replaceable",
                        "repairable": False,
                        "ttf": [1000.0, 1200.0, 900.0],
                        "repair_times": [],
                        "feasibility": 0.1,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "MissingRepairTimes",
        raw,
        T_missao=100.0,
        n_sim=10,
        n_points=1,
        n_workers=1,
        seed=123,
    )

    assert "MTTR fallback de 1h" in result["method_note"]
    assert "Sem_TTR" in result["method_note"]
    assert result["blocks"][0]["repair_process"] == "fallback_1h"
    assert result["blocks"][0]["repair_source"] == "fallback_1h"


def test_simulate_ram_uses_fixed_mttr_for_single_repair_time():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "TTR_Fixo",
                        "model_type": "replaceable",
                        "repairable": False,
                        "ttf": [0.8, 1.0, 1.2, 0.9, 1.1],
                        "repair_times": [0.25],
                        "feasibility": 0.1,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "FixedMTTR",
        raw,
        T_missao=10.0,
        n_sim=200,
        n_points=1,
        n_workers=1,
        seed=123,
    )

    assert result["blocks"][0]["repair_process"] == "fixed_mttr"
    assert result["blocks"][0]["repair_source"] == "fixed_mttr"
    assert set(result["M_cdf_times"]) == {0.25}


def test_ram_maintainability_cdf_downsampling_preserves_all_percentiles():
    samples = np.linspace(0.1, 10.0, 10_000)

    times, probabilities = _downsample_empirical_cdf(samples, max_points=200)

    assert len(times) == len(probabilities) == 200
    assert probabilities[-1] == 1.0
    assert times[-1] == pytest.approx(10.0)
    median_index = min(range(len(probabilities)), key=lambda i: abs(probabilities[i] - 0.50))
    p95_index = min(range(len(probabilities)), key=lambda i: abs(probabilities[i] - 0.95))
    assert times[median_index] == pytest.approx(5.05, abs=0.06)
    assert times[p95_index] == pytest.approx(9.50, abs=0.06)


def test_virtual_age_repair_policies_are_deterministic():
    previous_age = 100.0
    interval = 40.0

    assert _virtual_age_after_repair("perfect_repair", 0.0, previous_age, interval) == 0.0
    assert _virtual_age_after_repair("minimal_repair", 1.0, previous_age, interval) == 140.0
    assert _virtual_age_after_repair("imperfect_kijima_i", 0.25, previous_age, interval) == 110.0
    assert _virtual_age_after_repair("imperfect_kijima_ii", 0.25, previous_age, interval) == 35.0


def test_simulate_ram_reports_kijima_repair_policy():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Kijima_Item",
                        "model_type": "replaceable",
                        "repairable": False,
                        "ttf": [0.8, 1.0, 1.2, 0.9, 1.1],
                        "repair_times": [0.25],
                        "repair_policy": "imperfect_kijima_i",
                        "repair_effectiveness_q": 0.35,
                        "feasibility": 0.1,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "KijimaPolicy",
        raw,
        T_missao=5.0,
        n_sim=50,
        n_points=1,
        n_workers=1,
        seed=123,
    )

    block = result["blocks"][0]
    assert block["repair_policy"] == "imperfect_kijima_i"
    assert block["repair_effectiveness_q"] == 0.35
    assert "imperfect_kijima_i(q=0.35)" in result["method_note"]


def test_simulate_ram_repairs_block_with_competing_failure_modes():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Compressor_FM",
                        "model_type": "repairable_failure_modes",
                        "failure_process": "competing_modes",
                        "repair_process": "fixed_mttr",
                        "repair_policy": "perfect_repair",
                        "repair_effectiveness_q": 0.0,
                        "repairable": False,
                        "ttf": [],
                        "repair_times": [0.1],
                        "feasibility": 0.4,
                        "r_max": 0.99,
                        "failure_modes": [
                            {"name": "Selo", "ttf": [0.8, 1.0, 1.2], "suspended": []},
                            {"name": "Mancal", "ttf": [1.1, 1.3, 1.5], "suspended": []},
                        ],
                    },
                ],
            },
        },
    }

    specs = _build_block_specs(raw)
    assert specs[0].failure_process == "competing_modes"
    assert specs[0].repair_process == "fixed_mttr"
    assert specs[0].mode_dists is not None
    assert len(specs[0].mode_dists) == 2

    result = simulate_ram(
        "RepairableFailureModes",
        raw,
        T_missao=5.0,
        n_sim=100,
        n_points=2,
        n_workers=1,
        seed=123,
    )

    block = result["blocks"][0]
    assert block["failure_process"] == "competing_modes"
    assert block["repair_process"] == "fixed_mttr"
    assert block["enf"] > 1.0
    assert block["availability_mean"] > 0.80


def test_virtual_age_sampling_uses_closed_form_for_lognormal(monkeypatch):
    def fail_brentq(*args, **kwargs):
        raise AssertionError("brentq should not be used for lognormal virtual-age sampling")

    monkeypatch.setattr("rbd.engine_sim.brentq", fail_brentq)
    dist = engine.Distribution("lognormal", {"mu_ln": 7.0, "sigma_ln": 0.4}, aicc=0.0)
    rng = __import__("numpy").random.default_rng(42)

    sample = _sample_lifetime_from_virtual_age(dist, virtual_age=1000.0, rng=rng)

    assert sample >= 0.0


def test_simulate_ram_does_not_repair_pure_nonrepairable_without_ttr():
    raw = {
        "root_gate": {"name": "G_ROOT"},
        "gates": {
            "G_ROOT": {
                "type": "series",
                "children": [
                    {
                        "kind": "block",
                        "name": "Nao_Reparavel",
                        "model_type": "non_repairable",
                        "repairable": False,
                        "ttf": [0.8, 1.0, 1.2, 0.9, 1.1],
                        "repair_times": [],
                        "feasibility": 0.1,
                        "r_max": 0.99,
                    },
                ],
            },
        },
    }

    result = simulate_ram(
        "PureNonRepairable",
        raw,
        T_missao=10.0,
        n_sim=200,
        n_points=1,
        n_workers=1,
        seed=123,
    )

    assert result["A_mean_curve"][-1] < 0.3
    assert result["blocks"][0]["repair_process"] == "none"
    assert "Nao_Reparavel" not in result["method_note"]


def test_cli_req_reports_non_json_error(monkeypatch, capsys):
    def fake_request(method, url, timeout=30, **kwargs):
        return httpx.Response(
            500,
            text="Internal Server Error",
            request=httpx.Request(method, url),
        )

    monkeypatch.setattr("rbd.cli.httpx.request", fake_request)

    with pytest.raises(SystemExit):
        cli._req("GET", "/boom")

    captured = capsys.readouterr()
    assert "Internal Server Error" in captured.out


def test_cli_req_sends_bearer_token_when_configured(monkeypatch):
    captured = {}

    def fake_request(method, url, timeout=30, headers=None, **kwargs):
        captured.update({"method": method, "url": url, "headers": headers})
        return httpx.Response(
            200,
            json={"ok": True},
            request=httpx.Request(method, url),
        )

    monkeypatch.setattr("rbd.cli.AUTH_TOKEN", "abc123")
    monkeypatch.setattr("rbd.cli.httpx.request", fake_request)

    assert cli._req("GET", "/secure") == {"ok": True}
    assert captured["headers"]["Authorization"] == "Bearer abc123"


def test_cli_req_reports_read_timeout_without_traceback(monkeypatch, capsys):
    def fake_request(method, url, timeout=30, **kwargs):
        raise httpx.ReadTimeout("timed out", request=httpx.Request(method, url))

    monkeypatch.setattr("rbd.cli.httpx.request", fake_request)

    with pytest.raises(SystemExit):
        cli._req("GET", "/slow", timeout=12)

    captured = capsys.readouterr()
    assert "A API não respondeu em 12s" in captured.out
    assert "Traceback" not in captured.out


def test_cli_simulate_uses_long_timeout(monkeypatch):
    captured = {}

    def fake_req(method, path, **kwargs):
        captured.update({"method": method, "path": path, **kwargs})
        raise SystemExit(0)

    monkeypatch.setattr("rbd.cli._req", fake_req)
    monkeypatch.setattr("rbd.cli.SIM_TIMEOUT", 123.0)

    with pytest.raises(SystemExit):
        cli.simulate(
            "S1",
            T=1000.0,
            n_sim=100,
            n_points=10,
            confidence=0.9,
            workers=1,
            seed=42,
            timeout=123.0,
        )

    assert captured["method"] == "GET"
    assert captured["path"] == "/systems/S1/simulate"
    assert captured["timeout"] == 123.0


def test_cli_report_saves_default_pdf_under_reports(monkeypatch, tmp_path):
    def fake_request(method, url, params=None, timeout=300, headers=None):
        return httpx.Response(
            200,
            content=b"%PDF-1.4\n%%EOF",
            request=httpx.Request(method, url),
        )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("rbd.cli.httpx.request", fake_request)

    cli.report(
        "S1",
        t=1000.0,
        mtbf_target=None,
        f_max=0.75,
        n_sim=0,
        analyst="",
        company="",
        output=None,
    )

    assert (tmp_path / "reports" / "S1_t1000.pdf").read_bytes().startswith(b"%PDF")


def test_failure_mode_create_returns_suspensions(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db.failure_mode_exists", lambda system, block, name: False)
    captured = {}
    monkeypatch.setattr(
        "rbd.main.db.create_failure_mode",
        lambda system, block, name, ttf, suspended: captured.update(
            system=system, block=block, name=name, ttf=ttf, suspended=suspended
        ),
    )

    response = TestClient(app).post("/systems/S1/blocks/B1/modes", json={
        "name": "Rolamento", "ttf": [400, 400], "suspended": [1000, 1000, 1000],
    })

    assert response.status_code == 201
    assert response.json()["suspended"] == [1000, 1000, 1000]
    assert captured["ttf"] == [400, 400]
    assert captured["suspended"] == [1000, 1000, 1000]


def test_failure_mode_update_replaces_named_observations(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db.failure_mode_exists", lambda system, block, name: name == "Antigo")
    captured = {}

    def update(system, block, mode, new_name, ttf, suspended):
        captured.update(system=system, block=block, mode=mode, new_name=new_name,
                        ttf=ttf, suspended=suspended)
        return {"name": new_name, "ttf": ttf, "suspended": suspended,
                "block": block, "system": system}

    monkeypatch.setattr("rbd.main.db.update_failure_mode", update)
    response = TestClient(app).patch("/systems/S1/blocks/B1/modes/Antigo", json={
        "name": "Vazamento", "ttf": [400, 600], "suspended": [1000],
    })

    assert response.status_code == 200
    assert response.json()["name"] == "Vazamento"
    assert response.json()["suspended"] == [1000]
    assert captured == {"system": "S1", "block": "B1", "mode": "Antigo",
                        "new_name": "Vazamento", "ttf": [400, 600], "suspended": [1000]}


def test_failure_mode_update_rejects_duplicate_name(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db.failure_mode_exists", lambda system, block, name: True)
    response = TestClient(app).patch("/systems/S1/blocks/B1/modes/Antigo", json={
        "name": "Existente", "ttf": [400], "suspended": [],
    })
    assert response.status_code == 409


def test_failure_mode_update_rejects_invalid_observations(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    client = TestClient(app)
    for payload in [
        {"name": "Vazamento", "ttf": [], "suspended": []},
        {"name": "Vazamento", "ttf": [400], "suspended": [0]},
        {"name": " ", "ttf": [400], "suspended": []},
    ]:
        response = client.patch("/systems/S1/blocks/B1/modes/Antigo", json=payload)
        assert response.status_code == 422


def test_update_failure_mode_clears_prior_after_replacing_data(monkeypatch):
    captured = {}

    class FakeResult:
        def single(self):
            return {"name": "Novo", "ttf": [400.0], "suspended": [1000.0],
                    "block": "B1", "system": "S1"}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, query, **params):
            captured.update(query=query, params=params)
            return FakeResult()

    monkeypatch.setattr("rbd.db.session", lambda: FakeSession())
    updated = db.update_failure_mode("S1", "B1", "Antigo", "Novo", [400.0], [1000.0])
    assert updated["name"] == "Novo"
    assert captured["params"]["suspended"] == [1000.0]
    assert "fm.prior_params = null" in captured["query"]


def test_append_block_suspended_route_preserves_existing_observations(monkeypatch):
    appended = {}
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db.list_blocks", lambda system: [{
        "name": "B1", "model_type": "non_repairable", "suspended": [500.0],
    }])

    def fake_append(system, block, suspended):
        appended.update({"system": system, "block": block, "suspended": suspended})
        return {
            "name": block, "model_type": "non_repairable", "ttf": [100.0, 200.0],
            "suspended": [500.0, *suspended], "repairable": False,
            "repair_times": [], "feasibility": 0.5, "r_max": 1.0,
            "custo_pmm": None, "codigo_bom": None, "system": system,
        }

    monkeypatch.setattr("rbd.main.db.append_block_suspended", fake_append)
    client = TestClient(app)
    response = client.patch("/systems/S1/blocks/B1/suspended", json={"suspended": [1000.0, 1000.0]})
    assert response.status_code == 200
    assert appended == {"system": "S1", "block": "B1", "suspended": [1000.0, 1000.0]}
    assert response.json()["suspended"] == [500.0, 1000.0, 1000.0]
    assert response.json()["ttf"] == [100.0, 200.0]


def test_append_block_suspended_rejects_invalid_and_repairable_data(monkeypatch):
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.block_exists", lambda system, block: True)
    monkeypatch.setattr("rbd.main.db.list_blocks", lambda system: [{
        "name": "B1", "model_type": "repairable_crow",
    }])
    client = TestClient(app)
    assert client.patch("/systems/S1/blocks/B1/suspended", json={"suspended": [0]}).status_code == 422
    assert client.patch("/systems/S1/blocks/B1/suspended", json={"suspended": [1000]}).status_code == 400


def test_snapshot_separates_reliability_from_availability():
    from rbd.main import _snapshot_importance
    from rbd.models import ImportancePair, RGAMetrics

    metrics = RGAMetrics(
        lambda_=0.42, beta=0.61, trend="melhoria", mttf_at_t=45.88,
        intensity_at_t=0.0218, expected_failures=22, mttr=5, mttr_dist="fixed",
        availability=0.90, birnbaum_importance=0.8, criticality_importance=0.7,
    )
    assert _snapshot_importance(metrics, "availability") == {
        "birnbaum_importance": None, "criticality_importance": None,
    }
    assert _snapshot_importance(metrics, "reliability") == {
        "birnbaum_importance": 0.8, "criticality_importance": 0.7,
    }
    metrics.reliability_importance = ImportancePair(birnbaum=0.0, criticality=0.25)
    assert _snapshot_importance(metrics, "availability") == {
        "birnbaum_importance": 0.0, "criticality_importance": 0.25,
    }
