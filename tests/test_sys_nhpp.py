"""SYS_NHPP regression. Rounded screenshot, synthetic operating histories."""
from math import exp

import pytest
from fastapi.testclient import TestClient

from rbd import engine, main
from rbd.direct_canvas import compile_canvas
from rbd.models import Distribution


def fixture():
    # Two failure epochs reproduce beta and 1/rho at the last event.
    def crow(name, beta, interval, availability):
        age = 2 * beta * interval
        first = age * exp(-2 / beta)
        mttr = interval * (1 / availability - 1)
        return dict(name=name, system="SYS_NHPP", model_type="repairable_crow",
                    repairable=True, ttf=[first, age-first], repair_times=[mttr*.9, mttr*1.1])

    blocks = [crow("a", 1.5127, 78.3, .87873), crow("b", 1.0114, 85., .948697),
              dict(name="c", system="SYS_NHPP", model_type="non_repairable",
                   repairable=False, ttf=[80, 100, 120, 150], repair_times=[])]
    start, end, vote = "terminal:start", "terminal:end", "gate:KOON_01"
    ids = ["block:"+name for name in "abc"]
    nodes = [dict(id=n, position=dict(x=x,y=y)) for n,x,y in [
        (start,0,170), (ids[0],230,0), (ids[1],230,170), (ids[2],230,340),
        (vote,570,170), (end,820,170)]]
    edges = [(start,i) for i in ids] + [(i,vote) for i in ids] + [(vote,end)]
    canvas = dict(version=4, nodes=nodes, edges=[dict(source=a,target=b) for a,b in edges])
    gates = [dict(name="KOON_01", system="SYS_NHPP", type="koon", k=2)]
    return canvas, blocks, gates


def weibull(self):
    # Original TTFs unavailable. Pin only the reported lifetime fit.
    self.dist = Distribution("weibull", {"beta":3.4179, "eta":130.3896}, 0.)


def vote(a, b, c):
    return a*b + a*c + b*c - 2*a*b*c


def test_sys_nhpp(monkeypatch):
    monkeypatch.setattr(engine.BlockNode, "fit", weibull)
    raw = compile_canvas(*fixture())
    result = engine.calc("SYS_NHPP", raw, 240, curve_ts=[0,240])
    c = exp(-(240/130.3896)**3.4179)
    avail = [.87873, .948697, c]
    rel = [exp(-2*((1+240/(2*beta*interval))**beta-1))
           for beta,interval in [(1.5127,78.3),(1.0114,85.)]] + [c]
    assert result.availability == pytest.approx(vote(*avail))
    assert round(result.availability*100,3) == 83.370
    assert result.R == pytest.approx(vote(*rel))
    assert result.F == pytest.approx(1-result.R)
    assert result.curve == [(0,1.),(240,result.R)]
    assert result.metrics.availability_method == "current_intensity_proxy"
    rows = {b.name:b for b in result.blocks_r+result.blocks_nr}
    for i,name in enumerate("abc"):
        m = rows[name].metrics
        assert rows[name].R_t == pytest.approx(rel[i])
        for probs, pair in [(rel,m.reliability_importance),(avail,m.availability_importance)]:
            x,y,z = probs[i],probs[(i+1)%3],probs[(i+2)%3]
            ib = y+z-2*y*z
            assert pair.birnbaum == pytest.approx(ib)
            assert pair.criticality == pytest.approx(ib*(1-x)/(1-vote(*probs)))
        assert m.criticality_importance == m.availability_importance.criticality
    assert rows["c"].metrics.criticality_importance == pytest.approx(.9626,abs=.0002)
    assert sorted(rows,key=lambda n:-rows[n].metrics.criticality_importance)==list("cab")


def test_sys_nhpp_api(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED","false")
    monkeypatch.setattr(engine.BlockNode, "fit", weibull)
    raw = compile_canvas(*fixture())
    monkeypatch.setattr(main,"_load_graph_or_400",lambda s:raw)
    monkeypatch.setattr(main.db,"get_canvas",lambda s:{"version":4})
    saved = []
    monkeypatch.setattr(main.db,"save_snapshots",lambda s,rows:saved.extend(rows))
    monkeypatch.setattr(main.db_tsdb,"save_snapshots",lambda s,rows:None)
    data = TestClient(main.app).get("/systems/SYS_NHPP/calc?t=240").json()
    criteria = TestClient(main.app).get("/systems/SYS_NHPP/criteria?t=240").json()
    assert criteria["importance_basis"] == "availability"
    assert criteria["components"][0]["component"] == "c"
    assert criteria["R_sistema"] == data["R"]
    assert criteria["A_sistema"] == data["availability"]
    a = next(i for i in criteria["components"] if i["component"] == "a")
    assert a["R_t"] < .03 and a["availability"] > .87
    assert data["R"] < .003 < data["availability"]
    assert len(saved)==3
    for row in saved:
        assert row["R_sistema"] == data["R"]
        b = next(i for i in data["blocks_r"]+data["blocks_nr"] if i["name"]==row["block"])
        assert row["R_componente"] == b["R_t"]
        assert row["criticality_importance"] == b["metrics"]["reliability_importance"]["criticality"]


def test_sys_nhpp_repair_duration_changes_only_availability(monkeypatch):
    monkeypatch.setattr(engine.BlockNode, "fit", weibull)
    canvas, blocks, gates = fixture()
    def calculate():
        return engine.calc("SYS_NHPP", compile_canvas(canvas, blocks, gates), 240)
    before = calculate()
    blocks[0]["repair_times"] = [20., 24.]
    after = calculate()
    assert after.availability < before.availability
    assert after.R == pytest.approx(before.R)
    c1, c2 = before.blocks_nr[0].metrics, after.blocks_nr[0].metrics
    assert c1.reliability_importance == c2.reliability_importance
    assert c1.availability_importance != c2.availability_importance


@pytest.mark.parametrize("repairable", [True, False])
def test_homogeneous_metric_contract(monkeypatch, repairable):
    monkeypatch.setattr(engine.BlockNode, "fit", weibull)
    _, blocks, _ = fixture()
    block = blocks[0 if repairable else 2]
    raw = dict(root_gate={"name":"g"}, gates={"g":dict(type="series",
               children=[dict(block, kind="block")])})
    out = engine.calc("single", raw, 240)
    row = (out.blocks_r or out.blocks_nr)[0]
    assert out.R == row.R_t
    assert row.metrics.reliability_importance.birnbaum == 1
    if repairable:
        assert out.availability == pytest.approx(.87873)
        assert out.availability != out.R
        assert row.metrics.availability_importance.birnbaum == 1
    else:
        assert out.availability is None
        assert out.metrics.value == out.R
        assert row.metrics.availability_importance is None
