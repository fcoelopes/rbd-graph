"""Independent reference values from lifelines 0.30.3 on a synthetic tied sample."""
import math

import pytest
from fastapi.testclient import TestClient

from rbd import main, survival as s

TIMES = [4,5,5,7,8,9,11,13,14,15,16,18,19,20,21,24,25,27,30,32]
EVENTS = [1,1,1,0,1,0,1,1,0,1,1,1,0,1,0,1,1,0,1,0]
X = [2,4,3,4,2,1,3,2,4,1,2,3,3,1,2,4,1,3,1,2]


def payload(model="cox"):
    return dict(model=model, features=[dict(name="Carga")], mission=15, profiles=[0,1],
                rows=[dict(stop=t,event=e,values=[str(x)]) for t,e,x in zip(TIMES,EVENTS,X)])


@pytest.mark.parametrize("model,coef,se,ll,prob",[
    ("cox",.086545,.272964,-29.289668,[.640987,.589317]),
    ("weibull_ph",.057899,.267435,-52.068209,[.627351,.592450]),
    ("weibull_aft",-.031596,.145218,-52.068209,[.627351,.592450]),
    ("lognormal_aft",-.098464,.173133,-52.228166,[.591969,.487230]),
])
def test_lifelines_reference(model,coef,se,ll,prob):
    result=TestClient(main.app).post("/systems/analysis/survival",json=payload(model))
    assert result.status_code==200
    data=result.json()
    assert data["failures"]==13 and data["censored"]==7
    assert data["survival"]==pytest.approx(prob,abs=3e-6)
    assert data["log_likelihood"]==pytest.approx(ll,abs=2e-6)
    effect=data["effects"][0]
    assert effect["coef"]==pytest.approx(coef,abs=3e-6)
    assert effect["se"]==pytest.approx(se,abs=2e-6)
    assert effect["low"] < effect["ratio"] < effect["high"]
    assert effect["ratio"]==pytest.approx(math.exp(coef),abs=3e-6)


def test_ph_and_aft_parametrization():
    ph,aft=[s.analyze(s.Study(**payload(m))) for m in ("weibull_ph","weibull_aft")]
    assert ph["survival"]==pytest.approx(aft["survival"])
    assert ph["effects"][0]["coef"]==pytest.approx(-aft["effects"][0]["coef"]*aft["parameters"]["shape"])


def test_cox_start_stop_lifelines_time_varying():
    data=payload()
    rows=[]
    for i,(t,e,x) in enumerate(zip(TIMES,EVENTS,X)):
        if t>10:
            rows.append(dict(subject=str(i),stop=10,event=0,values=[str(x)]))
            x+=i%3
        rows.append(dict(subject=str(i),start=10 if t>10 else 0,stop=t,event=e,values=[str(x)]))
    data["rows"]=rows
    result=s.analyze(s.Study(**data))
    assert result["units"]==20 and result["censored"]==7
    assert result["effects"][0]["coef"]==pytest.approx(-.047773,abs=2e-6)
    assert result["effects"][0]["se"]==pytest.approx(.22055,abs=2e-6)
    assert result["log_likelihood"]==pytest.approx(-29.316093799,abs=1e-6)
    data["model"]="weibull_ph"
    with pytest.raises(ValueError):
        s.Study(**data)


def test_extrapolation_and_categories():
    data=payload()
    data["mission"]=50
    data["features"].append(dict(name="Marca",kind="category"))
    for i,row in enumerate(data["rows"]):
        row["values"].append("A" if i%3 else "B")
    result=s.analyze(s.Study(**data))
    assert result["references"]==["Marca = A"]
    assert result["survival"]==[None,None]
    assert len(result["effects"])==2


def test_data_by_failure_and_censor_order(monkeypatch):
    source=dict(kind="block",name="X",ttf=[4,5],suspended=[9])
    journal=dict(variables=[dict(name="Z",basis="observation",kind="numeric",
                                 readings=[dict(observation=1,censored=True,value="8"),
                                           dict(observation=2,value="3")])])
    ctx={"S":dict(blocks={"X":dict(journal=journal)},shared=[dict(name="Y",basis="interval")])}
    run=dict(original="X",inputs=dict(system="S",context=ctx,t=1,graph=dict(gates={"g":dict(children=[source])})))
    monkeypatch.setattr(main,"frozen_version",lambda *args:run)
    result=TestClient(main.app).get("/systems/S/blocks/new/versions/v/survival").json()
    assert [r["values"] for r in result["rows"]]==[[""],["3"],["8"]]
    assert result["excluded"]==["Y"]
    source["repairable"]=True
    assert not s.dataset(run)["rows"]
    source.update(repairable=False,failure_modes=[{"name":"F"}])
    assert not s.dataset(run)["rows"]


@pytest.mark.parametrize("problem",["separation","constant","collinear","missing","no_events","overlap","after_failure","binary","infinite"])
def test_reject_invalid_studies(problem):
    data=payload()
    if problem=="collinear":
        data["features"].append(dict(name="X2"))
    if problem=="binary":
        data["features"][0]["kind"]="binary"
    for i,row in enumerate(data["rows"]):
        if problem=="constant":row["values"]=["1"]
        if problem=="collinear":row["values"]*=2
        if problem=="separation":row["values"]=[str(i)]
        if problem=="infinite":row["values"]=["inf"]
        if problem=="missing" and not i:row["values"]=[""]
        if problem=="no_events":row["event"]=0
        if problem in ("overlap","after_failure"):
            row["subject"]="X"
            if problem=="overlap":row["event"]=0
            elif i:row["start"]=TIMES[i-1]
    assert TestClient(main.app).post("/systems/analysis/survival",json=data).status_code==422


@pytest.mark.parametrize("model",["cox","weibull_ph","weibull_aft","lognormal_aft"])
def test_large_censored_two_covariate_fit(model):
    import numpy as np
    rng = np.random.default_rng(42)
    x = rng.normal(size=(1000, 2))
    times = 2000*rng.weibull(1.3, len(x))*np.exp(.4*x[:,0]-.3*x[:,1])
    rows = [dict(stop=min(t,3000),event=int(t<3000),values=list(map(str,x[i]))) for i,t in enumerate(times)]
    fit=s.analyze(s.Study(model=model,rows=rows,features=[dict(name="X"),dict(name="Y")],
                          profiles=[0,1],mission=1000))
    sign = 1 if model.endswith("_aft") else -1
    assert fit["effects"][0]["coef"]*sign > 0
    assert fit["effects"][1]["coef"]*sign < 0
    assert all(0 < r < 1 for r in fit["survival"])
