from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from rbd import db, main, timeline, versions


def frozen():
    events = [dict(action="Alinhar", kind="BD", code="M", fef=0, ttr=2), {}, {}, {}]
    fixed = dict(name="Marca", scope="local", kind="category", basis="fixed", readings=[dict(value="ABC")])
    load = dict(name="Carga", unit="%", scope="system", kind="numeric", basis="interval",
                readings=[dict(start=0,stop=10,value="80,5"),dict(start=10,stop=20,value="99")])
    journal = dict(events=events, variables=[fixed])
    raw = dict(gates={"G":dict(children=[dict(kind="block",name="old",repairable=True,
                                              ttf=[10,1,9,3],suspended=[])])})
    context = {"S":dict(shared=[load],blocks={"old":dict(journal=journal)})}
    return dict(original="old",inputs=dict(system="S",graph=raw,context=context))


def row(n, **changes):
    return dict(dict(id=str(n),model="repairable_crow",scenario="operational",t=100,bx=10,
                     failures=n,exposure=n*10,censored=0), **changes)


def test_link_at_right_endpoint_gap_and_zero_fef():
    group = timeline.build(frozen(), [], "id")["groups"][0]
    assert [p["epoch"] for p in group["points"]] == [10,11,20,23]
    assert group["points"][0]["fef"] == 0
    assert group["points"][0]["conditions"] == ["Carga (%) = 80,5"]
    assert group["points"][1]["conditions"] == ["Carga (%) = 99"]
    assert group["points"][3]["conditions"] == []
    assert group["variables"][0]["points"][0]["actions"] == ["F1 · Alinhar"]
    assert group["variables"][0]["points"][0]["value"] == 80.5
    assert group["fixed"] == ["Marca = ABC"]


def test_modes_and_censoring_are_not_a_recurrent_clock():
    run = frozen()
    block = run["inputs"]["graph"]["gates"]["G"]["children"][0]
    block.update(repairable=False, failure_modes=[dict(name="P",ttf=[10],suspended=[2]),
                                                 dict(name="Q",ttf=[20],suspended=[])])
    material = dict(name="Lote",kind="category",scope="local",basis="observation",
                    readings=[dict(observation=1,censored=True,value="L1")])
    run["inputs"]["context"]["S"]["blocks"]["old"]["modes"]={"P":dict(variables=[material])}
    p,q = timeline.build(run, [], "v")["groups"]
    assert p["points"][0]["epoch"] is None
    assert not p["points"][0]["conditions"]
    assert p["censored"][0]["conditions"] == ["Lote = L1"]
    assert not p["variables"][0]["numeric"]
    assert q["points"][0]["value"]==20 and not q["censored"]


def test_exclude_future_recalculations_and_incompatible_versions():
    history=[row(10), row(9), row(9,id="duplicate"),row(7,t=200),row(6,bx=1),
             row(5,scenario="rga_frozen"),row(4,model="failure_modes"),row(3),row(1)]
    assert [r["id"] for r in timeline.snapshots(history,"9")]==["1","3","9"]


def test_stable_regime_and_known_shift():
    stable=timeline.Detection(values=[10]*30).analyze()
    assert stable["map_run_lengths"]==list(range(1,31))
    assert stable["detected"]==[] and stable["regimes"][0]["trend"]=="estável"
    shift=timeline.Detection(values=[10,11,9]*5+[50,52,48]*5).analyze()
    assert shift["detected"]==[15]
    assert [r["mean"] for r in shift["regimes"]]==[10,50]
    assert "changepoint_probs" not in shift


@pytest.mark.parametrize("values,hazard", [([1,2],50),([1]*501,50),([1,2,3],1),([1e200]*4,50)])
def test_reject_invalid_analysis(values,hazard):
    res=TestClient(main.app).post("/systems/analysis/bocpd",json=dict(values=values,hazard_lambda=hazard))
    assert res.status_code==422


def test_timeline_and_detection_routes(monkeypatch):
    monkeypatch.setattr(db,"session",MagicMock())
    monkeypatch.setattr(db,"system_exists",lambda s:s=="S")
    monkeypatch.setattr(versions,"load",lambda session,s,b,v:frozen() if b=="new" else None)
    monkeypatch.setattr(versions,"history",lambda *args:[row(2),row(1)])
    client=TestClient(main.app)
    path="/systems/S/blocks/new/versions/2/timeline"
    assert client.get(path.replace("new","other")).status_code==404
    data=client.get(path).json()
    assert data["versions"][0]["id"]=="1"
    response=client.post("/systems/analysis/bocpd",json=dict(values=[p["value"] for p in data["groups"][0]["points"]]))
    assert response.json()["n_points"]==4


def test_fractional_epoch_at_interval_boundary():
    v=dict(name="X", kind="numeric", basis="interval",
           readings=[dict(start=0,stop=.3,value="1"),dict(start=.3,stop=.8,value="2")])
    e=dict(epoch=.1+.2,conditions=[],action="")
    timeline.variable_series(v,[e],"")
    assert e["conditions"]==["X = 1"]
