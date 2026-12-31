import math
import pytest
from rbd.continuous_bco import Improvement, solve


def run(target=.95, kind="series", rows=None, scale="relative"):
    rows = rows or [dict(name="a", reference=.9, feasibility=.5, r_max=1, catalog={"ci_scale":100}, cp=900)]
    gate = dict(type=kind, k=1, children=[dict(name=r["name"], kind="block") for r in rows])
    raw = dict(root_gate={"name":"g"}, gates={"g":gate})
    return solve(raw, Improvement(mode="continuous", hours=120, target=target, scale=scale), rows)


def test_single_exact_curve():
    r = run()
    assert r["achieved"] >= .95
    assert r["cost"] == pytest.approx(math.expm1(.5))
    assert run(scale="ci")["cost"] == pytest.approx(100*r["cost"])
    assert run(.89)["cost"] == 0
    assert run(1)["method"] == "infeasible"


def test_heterogeneous():
    rows = [dict(name="a", reference=.8, feasibility=0., r_max=.91),
            dict(name="b", reference=.8, feasibility=.9, r_max=1.)]
    r = run(.76, rows=rows)
    assert r == run(.76, rows=rows)
    a,b = r["plan"]
    assert a["after"] < .91 and b["after"] > a["after"]
    assert a["after"]*b["after"] >= .76
    assert run(.92,rows=rows)["method"] == "infeasible"
    for kind in ("parallel", "koon"):
        assert run(.98,kind,rows)["achieved"] >= .98
    rows[0]["r_max"] = .75
    assert run(.75,rows=rows)["plan"][0]["cost"] == 0
    with pytest.raises(ValueError):
        run(.75,rows=rows,scale="ci")
    rows[1]["feasibility"] = 1
    with pytest.raises(ValueError):
        run(.75,rows=rows)


def test_route_uses_saved_fields(monkeypatch):
    from fastapi.testclient import TestClient
    from rbd import main
    from rbd.models import Distribution

    gate = dict(type="series", children=[dict(name="A", kind="block")])
    raw = dict(root_gate={"name":"g"}, gates={"g":gate})
    row = dict(name="A", model_type="non_repairable", ttf=[1,2,3,4],
               feasibility=.5, r_max=.98, catalog={"ci_scale":1200}, custo_pmm=9000)
    monkeypatch.setenv("AUTH_REQUIRED","false")
    monkeypatch.setattr(main,"_load_graph_or_400",lambda system:raw)
    monkeypatch.setattr(main.db,"get_canvas",lambda system:{"version":4})
    monkeypatch.setattr(main.db,"list_blocks",lambda system:[row])
    dist = Distribution("exponential", {"lambda_":-math.log(.91299)/120}, 0)
    monkeypatch.setattr("rbd.engine.fit_best",lambda *args:(dist,[],False))
    client = TestClient(main.app)
    body = dict(mode="continuous",hours=120,target=.95,scale="ci")
    result = client.post("/systems/demo/bco",json=body).json()
    assert result["initial"] == pytest.approx(.91299)
    assert result["achieved"] >= .95
    assert result["cost"] == pytest.approx(1200*math.expm1(.5*(.95-.91299)/.03))
    row["r_max"] = .94
    assert client.post("/systems/demo/bco",json=body).json()["method"] == "infeasible"
