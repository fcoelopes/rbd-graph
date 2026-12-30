from pathlib import Path
import json
import pytest
from fastapi.testclient import TestClient
from rbd import main
from rbd.bco import Allocation, allocate
from rbd.direct_canvas import compile_canvas

EXAMPLE = Path(__file__).resolve().parents[1]/"docs/examples/bco-pumping.json"


def pumping():
    data = json.loads(EXAMPLE.read_text())
    start, end = "terminal:start", "terminal:end"
    blocks = [{"name": item["name"]} for item in data["components"]]
    ids = ["block:"+b["name"] for b in blocks]
    q,v,ma,ba,mb,bb = ids
    edges = [(start,q),(q,ma),(ma,ba),(q,mb),(mb,bb),(ba,v),(bb,v),(v,end)]
    canvas = dict(version=4, nodes=[dict(id=i) for i in [start,*ids,end]],
                  edges=[dict(source=a,target=b) for a,b in edges])
    return data, compile_canvas(canvas,blocks,[])


def test_pumping_case():
    data,raw = pumping()
    result = allocate(raw,Allocation(**data))
    assert result["method"] == "exact"
    assert result["combinations"] == "729"
    assert result["initial"] == pytest.approx(.88766466)
    assert result["achieved"] == pytest.approx(.980298617258)
    assert result["cost"] == result["bco_cost"] == 40200
    assert [i["action"] for i in result["plan"]] == [
        "Revisar","Trocar","Revisar","Revisar","Manter","Revisar"]
    assert allocate(raw,Allocation(**dict(data,target=.8)))["cost"] == 0
    assert allocate(raw,Allocation(**dict(data,target=.999)))["method"] == "infeasible"


def test_route(monkeypatch):
    data,raw = pumping()
    monkeypatch.setenv("AUTH_REQUIRED","false")
    monkeypatch.setattr(main,"_load_graph_or_400",lambda system:raw)
    monkeypatch.setattr(main.db,"get_canvas",lambda system:{"version":4})
    client = TestClient(main.app)
    response = client.post("/systems/pump/bco",json=data)
    assert response.status_code == 200, response.text
    assert response.json()["cost"] == 40200
    data["components"].pop()
    assert client.post("/systems/pump/bco",json=data).status_code == 422


def test_invalid_q_and_repeated_asset():
    data,raw = pumping()
    data["components"][0].pop("q")
    with pytest.raises(ValueError):
        Allocation(**data)
    data,raw = pumping()
    data["components"][1]["name"] = data["components"][0]["name"]
    with pytest.raises(ValueError):
        allocate(raw,Allocation(**data))


def test_vote_without_actions():
    data,raw = pumping()
    rows = data["components"][:3]
    for item in rows:
        item.update(overhaul=None,replacement=None)
    gate = dict(type="koon", k=2, children=[dict(kind="block",name=b["name"]) for b in rows])
    raw = dict(gates={"v":gate},root_gate={"name":"v"})
    result = allocate(raw,Allocation(hours=4000,target=.1,components=rows))
    a,b,c = [item["before"] for item in result["plan"]]
    assert result["initial"] == pytest.approx(a*b+a*c+b*c-2*a*b*c)
    assert result["combinations"] == "1"


def test_heuristic_only():
    data,_ = pumping()
    rows = [dict(data["components"][0],name=str(i)) for i in range(11)]
    gate = dict(type="series",children=[dict(kind="block",name=b["name"]) for b in rows])
    raw = dict(gates={"g":gate},root_gate={"name":"g"})
    request = Allocation(hours=4000,target=.91,components=rows)
    result = allocate(raw,request)
    assert result["method"]=="bco" and result["achieved"]>=.91
    assert result==allocate(raw,request)


def test_saved_inputs(monkeypatch):
    from rbd import engine
    from rbd.bco import BlockAllocation, allocate_blocks, block_inputs

    def fit(ttf, suspended):
        assert ttf == [1, 2, 3, 4] and suspended == [5]
        return engine.Distribution("weibull", {"beta": 2, "eta": 100}, 1), [], False

    monkeypatch.setattr(engine, "fit_best", fit)
    block = dict(name="A", model_type="non_repairable", ttf=[1, 2, 3, 4],
                 suspended=[5], custo_pmm=250, corrective_cost=10)
    raw = dict(root_gate={"name":"g"}, gates={"g":dict(type="series", children=[
        dict(kind="block", name="A")])})
    request = BlockAllocation(hours=10, target=.95, ages={"A":100})
    result = allocate_blocks(raw, request, [block])
    assert result["cost"] == 250 and result["inputs"][0]["cf"] == 10
    assert result["achieved"] == pytest.approx(0.99004983375)
    block["custo_pmm"] = None
    assert allocate_blocks(raw, request, [block])["method"] == "infeasible"
    block.update(custo_pmm=0, repair_effectiveness_q=1)
    assert allocate_blocks(raw, request, [block])["method"] == "infeasible"
    block.update(repair_effectiveness_q=0)
    assert allocate_blocks(raw, request, [block])["cost"] == 0
    for bad in [dict(block, ttf=[]), dict(block, model_type="failure_modes")]:
        assert block_inputs([bad])[0]["error"]
        with pytest.raises(ValueError):
            allocate_blocks(raw, request, [bad])
    with pytest.raises(ValueError):
        BlockAllocation(**request.model_dump(), components=[])
