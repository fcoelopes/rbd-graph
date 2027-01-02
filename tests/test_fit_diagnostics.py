import math

import pytest
from fastapi.testclient import TestClient

from rbd import db, engine
from rbd.direct_canvas import compile_canvas
from rbd.fit_diagnostics import empirical_cdf, lifetime_diagnostics
from rbd.main import app

TTF = [2145, 3031, 3373, 3847, 4347, 4624, 5381, 5568, 6591, 7171, 7765, 8893]


def graph(blocks):
    nodes = [{"id": "terminal:start"}, *[{"id": "block:" + b["name"]} for b in blocks], {"id": "terminal:end"}]
    return compile_canvas({"nodes": nodes, "edges": [
        {"source": a["id"], "target": b["id"]} for a, b in zip(nodes, nodes[1:])
    ]}, blocks, [])


def test_rank_and_manual_fit_changes_calculated_reliability():
    result = lifetime_diagnostics(TTF)
    assert result["recommended_distribution"] == "weibull"
    assert result["candidates"][0]["delta_aicc"] == 0
    assert [i["aicc"] for i in result["candidates"]] == sorted(i["aicc"] for i in result["candidates"])
    assert all(len(i["curve"]) == 161 for i in result["candidates"])
    assert all(0 <= y <= 1 for i in result["candidates"] for _, y in i["curve"])
    block = dict(name="Bomba", ttf=TTF, suspended=[], model_type="non_repairable")
    auto = engine.calc("S", graph([block]), 5000)
    block["selected_distribution"] = "exponential"
    manual = engine.calc("S", graph([block]), 5000)
    assert abs(auto.R - manual.R) > 0.01
    assert manual.R == pytest.approx(math.exp(-5000 / (sum(TTF) / len(TTF))))
    entries = manual.blocks_nr[0].aicc_table
    assert entries[0].dist_type == "weibull"
    assert [r.dist_type for r in entries if r.selected] == ["exponential"]
    assert manual.blocks_nr[0].ad_warn == next(r.ad_warn for r in entries if r.selected)
    from rbd.bco import block_inputs
    assert block_inputs([block])[0]["model"] == "exponential"


def test_km_censoring_and_ties():
    points = empirical_cdf([2, 4], [2, 5])
    assert points == [(0,0), (2,.25), (4,.625), (5,.625)]
    result = lifetime_diagnostics(TTF, [9000])
    assert result["suspensions"] == 1
    assert all(i["ad_p"] is None and i["ad_reason"] for i in result["candidates"])


def test_manual_mode_preserves_competing_risks_even_with_prior():
    modes = [
        dict(name="a", ttf=TTF, suspended=[], selected_distribution="exponential", prior_params={"dist_type":"normal"}),
        dict(name="b", ttf=[x * 1.25 for x in TTF], suspended=[], selected_distribution="exponential"),
    ]
    root = engine.build_tree(graph([dict(name="B", ttf=[], failure_modes=modes, model_type="failure_modes")]))
    total = sum(m["ttf"][i] for m in modes for i in range(len(TTF)))
    expected = math.exp(-4000 * (2 * len(TTF) / total))
    assert root.R(4000) == pytest.approx(expected)
    blocks = []
    engine._collect_nodes(root, blocks, [])
    assert all(m.dist.dist_type == "exponential" and m.new_prior is None for m in blocks[0].failure_modes)


def test_api_selection_reopens_and_uses_saved_property(monkeypatch):
    block = dict(name="Bomba", ttf=TTF, suspended=[], model_type="non_repairable")
    monkeypatch.setattr(db, "system_exists", lambda name: True)
    monkeypatch.setattr(db, "list_blocks", lambda system: [block])
    monkeypatch.setattr(db, "list_failure_modes", lambda *args: [])
    def persist(system, name, dist, mode):
        block["selected_distribution"] = dist
        return True
    monkeypatch.setattr(db, "set_lifetime_distribution", persist)
    client = TestClient(app)
    path = "/systems/S/blocks/Bomba/fit-diagnostics"
    assert client.get(path).json()["selected_distribution"] is None
    assert client.put(path, json={"distribution": "exponential"}).status_code == 200
    data = client.get(path).json()
    assert data["selected_distribution"] == "exponential"
    assert [r["dist_type"] for r in data["candidates"] if r["selected"]] == ["exponential"]
    assert engine.build_tree(graph([block])).R(4000) == pytest.approx(math.exp(-4000/(sum(TTF)/len(TTF))))
    assert client.put(path, json={"distribution": "gamma"}).status_code == 422
    assert client.put(path, json={"distribution": None}).status_code == 200
    assert client.get(path).json()["selected_distribution"] is None


def test_crow_not_treated_as_lifetime_and_mode_censors_other_modes(monkeypatch):
    block = dict(name="Bomba", ttf=TTF, model_type="repairable_crow")
    monkeypatch.setattr(db, "system_exists", lambda name: True)
    monkeypatch.setattr(db, "list_blocks", lambda system: [block])
    monkeypatch.setattr(db, "list_failure_modes", lambda *args: [
        dict(name="a", ttf=TTF, suspended=[9000]), dict(name="b", ttf=[4000, 6000])])
    monkeypatch.setattr(db, "load_prior", lambda *args: {"dist_type": "weibull"})
    client = TestClient(app)
    path = "/systems/S/blocks/Bomba/fit-diagnostics"
    assert client.get(path).status_code == 422
    block["model_type"] = "failure_modes"
    assert client.get(path).status_code == 422
    response = client.get(path, params={"mode": "a"})
    assert response.status_code == 200
    assert response.json()["suspensions"] == 3
    assert response.json()["has_prior"] is True


def test_database_override_is_loaded_in_direct_canvas(monkeypatch):
    block = dict(name="B", ttf=TTF, model_type="failure_modes", selected_distribution=None)
    canvas = {"version": 4, "nodes": [{"id": n} for n in ("terminal:start","block:B","terminal:end")],
              "edges": [{"source":"terminal:start","target":"block:B"},{"source":"block:B","target":"terminal:end"}]}
    monkeypatch.setattr(db, "get_canvas", lambda system: canvas)
    monkeypatch.setattr(db, "list_blocks", lambda system: [dict(block)])
    monkeypatch.setattr(db, "list_gates", lambda system: [])
    class Session:
        def run(self, query, **kwargs):
            assert "fm.selected_distribution" in query
            return [{"block":"B", "name":"a","ttf":TTF, "suspended": [], "prior":None, "selected_distribution":"exponential"}]
    raw = db._load_single(Session(), "S")
    assert engine.build_tree(raw).R(4000) == pytest.approx(math.exp(-4000/(sum(TTF)/len(TTF))))


def test_database_override_in_legacy_graph(monkeypatch):
    monkeypatch.setattr(db, "get_canvas", lambda system: {"version": 3})
    class Session:
        def run(self, query, **kwargs):
            if "INPUT]->(:System" in query:
                return [{"name":"g", "type":"series", "k":1}]
            if "OPTIONAL MATCH (child)" in query:
                assert "child.selected_distribution" in query
                return [{"gate_name":"g", "gate_type":"series","gate_k":1,"gate_auto_series":False,
                         "child_kind":"block","child_name":"B","child_ttf":TTF,
                         "child_model_type":"non_repairable","child_selected_distribution":"exponential"}]
            assert "fm.selected_distribution" in query
            return []
    raw = db._load_single(Session(), "S")
    assert engine.build_tree(raw).R(4000) == pytest.approx(math.exp(-4000/(sum(TTF)/len(TTF))))


def test_selection_only_updates_target_property(monkeypatch):
    from contextlib import contextmanager
    calls = []
    class Result:
        def single(self):
            return {"n": 1}
    class Session:
        def run(self, query, **kwargs):
            calls.append((query, kwargs))
            return Result()
    @contextmanager
    def session():
        yield Session()
    monkeypatch.setattr(db, "session", session)
    assert db.set_lifetime_distribution("S","B","normal")
    assert db.set_lifetime_distribution("S","B",None,"a")
    assert "MATCH (b:Block" in calls[0][0] and "SET b.selected_distribution = $distribution" in calls[0][0]
    assert "MATCH (fm:FailureMode" in calls[1][0] and "SET fm.selected_distribution = $distribution" in calls[1][0]
    assert calls[0][1] == {"system":"S","block":"B","distribution":"normal"}
    assert calls[1][1] == {"system":"S","block":"B","mode":"a","distribution":None}
