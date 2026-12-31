import math

import pytest
from fastapi.testclient import TestClient

from rbd import main
from rbd.models import Distribution
from rbd.portfolio import Catalog, Portfolio, optimize_portfolio


def offer(name, ci, reliability):
    return dict(name=name, ci=ci, model="exponential",
                params={"lambda_": -math.log(reliability)/120})


@pytest.fixture
def case(monkeypatch):
    dist = Distribution("exponential", {"lambda_":-math.log(.8)/120}, 0)
    monkeypatch.setattr("rbd.engine.fit_best", lambda *args: (dist, [], False))
    blocks = [dict(name=n, ttf=[1,2,3,4], model_type="non_repairable", custo_pmm=1,
                   catalog=dict(revision=1, alternatives=[
                       offer("Retrofit", price, .95), offer("Troca", 5000, .999),
                       offer("Parcial", 900, .86), offer("Obsoleta", 0, .75)]))
              for n, price in [("A", 1200.77), ("B", 800)]]
    gate = dict(type="series", children=[dict(name=n, kind="block") for n in "AB"])
    raw = dict(root_gate={"name":"g"}, gates={"g":gate})
    req = Portfolio(mode="portfolio", hours=120, target=.90, revisions={"A":1,"B":1})
    return raw, req, blocks


def test_cost_independence_and_mission(case):
    raw, req, blocks = case
    result = optimize_portfolio(raw, req, blocks)
    assert result["method"] == "exact" and result["combinations"] == "16"
    assert result["cost"] == 2000.77
    assert result["achieved"] == pytest.approx(.95**2)
    assert [b["action"] for b in result["plan"]] == ["Retrofit", "Retrofit"]
    blocks[0].update(custo_pmm=99999, corrective_cost=0)
    blocks[1]["custo_pmm"] = None
    assert optimize_portfolio(raw, req, blocks)["plan"] == result["plan"]
    req.hours = 240
    longer = optimize_portfolio(raw, req, blocks)
    assert longer["cost"] == 5800
    assert longer["achieved"] == pytest.approx((.999*.95)**2)
    assert [b["action"] for b in longer["plan"]] == ["Troca", "Retrofit"]
    req.target = 1
    assert optimize_portfolio(raw, req, blocks)["method"] == "infeasible"
    req.target = .1
    assert optimize_portfolio(raw, req, blocks)["cost"] == 0


def test_zero_and_empty(case):
    raw, req, blocks = case
    blocks[0]["catalog"]["alternatives"] = []
    blocks[1]["catalog"]["alternatives"] = [offer("Ajuste", 0, .98)]
    req.target = .77
    result = optimize_portfolio(raw, req, blocks)
    assert result["cost"] == 0
    assert [p["action"] for p in result["plan"]] == ["Manter", "Ajuste"]


def test_api_revision_and_validation(monkeypatch, case):
    raw, req, blocks = case
    monkeypatch.setenv("AUTH_REQUIRED","false")
    monkeypatch.setattr(main, "_require_system", lambda s: None)
    monkeypatch.setattr(main, "_load_graph_or_400", lambda s: raw)
    monkeypatch.setattr(main.db, "get_canvas", lambda s: {"version":4})
    monkeypatch.setattr(main.db, "list_blocks", lambda s: blocks)
    monkeypatch.setattr(main.db, "block_exists", lambda s,n: n=="A")
    def save(system, name, body):
        if body["revision"] != blocks[0]["catalog"]["revision"]:
            return False
        blocks[0]["catalog"] = dict(body, revision=body["revision"]+1)
        return True
    monkeypatch.setattr(main.db, "save_catalog", save)
    client = TestClient(main.app)
    url = "/systems/demo/blocks/A/improvements"
    data = dict(revision=1, alternatives=[offer("Teste", 55, .96)])
    assert client.put(url, json=data).json()["revision"] == 2
    assert client.put(url, json=data).status_code == 409
    assert client.post("/systems/demo/bco", json=req.model_dump()).status_code == 422
    req.revisions["A"] = 2
    assert client.post("/systems/demo/bco", json=req.model_dump()).json()["cost"] == 855
    assert client.get("/systems/demo/bco/inputs").json()[0]["catalog"]["revision"] == 2
    for options in [data["alternatives"]*2, [offer("X",-1,.9)],
                    [dict(offer("X",10,.9),params={"eta":0})]]:
        with pytest.raises(ValueError):
            Catalog(alternatives=options)
