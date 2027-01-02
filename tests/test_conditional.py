import math
import pytest
from fastapi.testclient import TestClient
from rbd import main, conditional as c
from test_recurrent import fleet, study
from test_survival import payload


def graph(kind="series"):
    motor=dict(kind="block",name="M",model_type="repairable_crow",repairable=True,
               ttf=[5,10,15,30],repair_times=[2.])
    bearing=dict(kind="block",name="B",model_type="non_repairable",ttf=[5,10,15,30,44,57])
    return dict(root_gate=dict(name="g"),gates={"g":dict(type=kind,k=1,children=[motor,bearing])})


def motor(model="nhpp"):
    return dict(block="M",study=study(model,fleet()),age=0 if model!="nhpp" else 20,values=["2"])


@pytest.mark.parametrize("model,expected",[("cox",.640987),("weibull_ph",.627351),
                                         ("weibull_aft",.627351),("lognormal_aft",.591969)])
def test_joint_scenario(model,expected):
    bearing=dict(block="B",study=payload(model),values=["2"])
    out=c.calculate(graph(),c.Scenario(mission=15,profiles=[motor(),bearing]))
    m=out["components"]["M"]
    assert out["components"]["B"]["R"]==pytest.approx(expected,abs=1e-6)
    assert out["R"]==pytest.approx(m["R"]*expected,abs=1e-6)
    assert out["availability"]==pytest.approx(expected/(1+2*out["profiles"]["M"]["intensity"]),abs=1e-6)
    assert m["reliability_importance"]["birnbaum"]==pytest.approx(expected,abs=1e-6)
    assert out["original"]["R"]!=out["R"]


@pytest.mark.parametrize("kind",["parallel","koon"])
def test_redundancy(kind):
    out=c.calculate(graph(kind),c.Scenario(mission=10,profiles=[motor()]))
    b=out["components"]["B"]["R"]
    m=out["components"]["M"]
    assert out["R"]==pytest.approx(1-(1-b)*(1-m["R"]))
    assert m["reliability_importance"]["criticality"]==pytest.approx(1)


@pytest.mark.parametrize("model",["ag","pwp_total","pwp_gap"])
def test_next_failure(model):
    p=motor(model)
    out=c.calculate(graph(),c.Scenario(mission=12,profiles=[p]))
    assert 0<out["components"]["M"]["R"]<1
    assert out["availability"] is None
    with pytest.raises(ValueError,match="acompanhamento"):
        c.calculate(graph(),c.Scenario(mission=60,profiles=[p]))


def test_endpoint(monkeypatch):
    monkeypatch.setattr(main,"_load_graph_or_400",lambda s:graph())
    monkeypatch.setattr(main,"_canvas_analysis_raw",lambda s,raw:raw)
    client=TestClient(main.app)
    url="/systems/S/conditional-rbd"
    data=c.Scenario(mission=10,profiles=[motor()]).model_dump()
    res=client.post(url,json=data)
    assert res.status_code==200,res.text
    out=res.json()
    assert out["components"]["M"]["R"]==pytest.approx(math.exp(-out["profiles"]["M"]["expected"]))
    data["profiles"][0]["block"]="B"
    assert client.post(url,json=data).status_code==422
    data["profiles"]*=2
    assert client.post(url,json=data).status_code==422


def test_reliasoft_without_repairs():
    epochs=[0,2.7,10.3,12.5,30.6,57,61.3,80,109.5,125,128.6,143.8,167.9,229.2,296.7,
            320.6,328.2,366.2,396.7,421.1,438.2,501.2,620]
    rows=[dict(start=a,stop=b,subject="M",event=1,values=[]) for a,b in zip(epochs,epochs[1:])]
    raw=graph()
    raw["gates"]["g"]["children"][0].update(ttf=[r["stop"]-r["start"] for r in rows],repair_times=[])
    p=dict(block="M",study=study("nhpp",rows),age=620,values=[])
    out=c.calculate(raw,c.Scenario(mission=20,profiles=[p]))
    assert out["availability"] is None
    assert out["profiles"]["M"]["beta"]==pytest.approx(.6142104)
    assert out["components"]["M"]["R"]==pytest.approx(.6484187)
    assert out["R"]==pytest.approx(out["original"]["R"])


def test_profile_changes_expected_count():
    p=motor()
    def forecast(x):
        return c.calculate(graph(),c.Scenario(mission=10,profiles=[dict(p,values=[x])]))["profiles"]["M"]
    assert forecast("5")["expected"]!=forecast("1")["expected"]
    assert any("fora do intervalo" in w for w in forecast("5")["warnings"])
