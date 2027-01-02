import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from rbd import main, recurrent as r


def fleet():
    rows=[]
    times=[[4,18,32],[9,20],[6,27,34],[12,24],[10,17,38],[8,29],[16,35],[7,26,39],[11,23],[14,30]]
    for i,events in enumerate(times):
        a=0
        for j,b in enumerate(events+[40]):
            if b<40:
                b+=(i+1)*(j+1)/100
            rows.append(dict(subject=str(i),start=a,stop=b,event=int(b<40),values=[str((i+2*j)%4+1)]))
            a=b
    return rows


def study(model,rows):
    return r.Study(rows=rows,model=model,features=[dict(name="X")] if rows[0]["values"] else [],
                   mission=20,age=620,profiles=[0,1])


@pytest.mark.parametrize("model,expected", [("ag",.057899),("pwp_total",.022901),("pwp_gap",.036456)])
def test_against_lifelines_time_varying(model,expected):
    # CoxTimeVaryingFitter 0.30.3. No ties, PWP stratified by failure order.
    obj=study(model,fleet())
    result=TestClient(main.app).post("/systems/analysis/recurrent",json=obj.model_dump())
    assert result.status_code==200
    fit=result.json()
    assert fit["effects"][0]["coef"]==pytest.approx(expected,abs=1e-6)
    assert fit["effects"][0]["se"]>0
    assert fit["strata"]==(1 if model=="ag" else 3)
    assert (fit["units"],fit["failures"],fit["exposure"])==(10,24,400)


def test_breslow_ties_and_cluster_variance_direct():
    rows=fleet()
    for row in rows:
        row.update(stop=round(row["stop"]),start=round(row["start"]))
    fit=r.analyze(study("pwp_gap",rows))
    coef=fit["effects"][0]["coef"]
    # Independent enumeration of the conditional risk sets.
    score=info=0
    residual=np.zeros(10)
    for k in range(3):
        group=[[x for x in rows if x["subject"]==str(i)] for i in range(10)]
        group=[g[k] for g in group if len(g)>k]
        for failure in group:
            if not failure["event"]:
                continue
            gap=failure["stop"]-failure["start"]
            risk=[x for x in group if x["stop"]-x["start"]>=gap]
            x=np.array([float(a["values"][0]) for a in risk])
            w=np.exp(coef*x)
            w/=w.sum()
            center=x-w@x
            score+=center[risk.index(failure)]
            info+=w@(center**2)
            for j,a in enumerate(risk):
                residual[int(a["subject"])]+=center[j]*(int(a==failure)-w[j])
    assert abs(score)<1e-5
    assert fit["effects"][0]["se"]==pytest.approx(np.linalg.norm(residual)/info,rel=1e-5)


def test_reliasoft_and_tail():
    epochs=[0,2.7,10.3,12.5,30.6,57,61.3,80,109.5,125,128.6,143.8,167.9,229.2,296.7,
            320.6,328.2,366.2,396.7,421.1,438.2,501.2,620]
    rows=[dict(start=a,stop=b,subject="motor",event=1,values=[]) for a,b in zip(epochs,epochs[1:])]
    fit=r.analyze(study("nhpp",rows))
    assert fit["shape"]==pytest.approx(.6142104)
    assert fit["lambda_centered"]==pytest.approx(.4239422)
    assert fit["forecasts"][0]["reliability"]==pytest.approx(.6484187)
    rows.append(dict(start=620,stop=700,subject="motor",event=0,values=[]))
    expected=22/sum(math.log(700/t) for t in epochs[1:])
    assert r.analyze(study("nhpp",rows))["shape"]==pytest.approx(expected)


def test_nhpp_static_rate_ratio_and_split_invariance():
    rows=[]
    for subject,epochs in [("0",[0,2,7,10]),("1",[0,1,3,4,6,8,9,10])]:
        for a,b in zip(epochs,epochs[1:]):
            rows.append(dict(subject=subject,start=a,stop=b,event=int(b<10),values=[subject]))
    fit=r.analyze(study("nhpp",rows))
    assert fit["effects"][0]["ratio"]==pytest.approx(3.)
    first=rows.pop(0)
    rows[:0]=[dict(first,stop=1,event=0),dict(first,start=1)]
    split=r.analyze(study("nhpp",rows))
    for key in ["shape","lambda_centered","log_likelihood"]:
        assert fit[key]==pytest.approx(split[key])


def test_interval_changes_and_incomplete_coverage():
    v=dict(name="X",kind="numeric",scope="local",basis="interval",
           readings=[dict(start=0,stop=3,value="2"),dict(start=3,stop=7,value="4")])
    ctx={"S":dict(blocks={"A":dict(journal=dict(variables=[v]))})}
    block=dict(name="A",kind="block",model_type="repairable_crow",ttf=[3,2],observation_end=8)
    graph=dict(gates={"g":dict(children=[block,dict(block,name="B")])})
    run=dict(inputs=dict(graph=graph,t=12,system="S",context=ctx),original="A")
    data=r.dataset(run)
    assert [(x["stop"],x["event"],x["values"][0]) for x in data["rows"]]==[(3,1,"2"),(5,1,"4"),(7,0,"4"),(8,0,"")]
    with pytest.raises(ValueError,match="Complete"):
        study("nhpp",data["rows"])
    assert len(r.dataset(run,True)["rows"])==7


@pytest.mark.parametrize("problem",["overlap","constant","single","missing","no_events"])
def test_invalid(problem):
    rows=fleet()
    if problem=="overlap":
        rows[1]["start"]=0
    if problem=="single":
        rows=rows[:4]
    if problem=="missing":
        rows[0]["values"]=[""]
    for row in rows:
        if problem=="constant":
            row["values"]=["1"]
        if problem=="no_events":
            row["event"]=0
    with pytest.raises(ValueError):
        r.analyze(study("ag",rows))


def test_nhpp_time_varying_full_likelihood():
    rows=fleet()
    fit=r.analyze(study("nhpp",rows))
    x=np.array([float(row["values"][0]) for row in rows])
    a=np.array([row["start"] for row in rows])
    b=np.array([row["stop"] for row in rows])
    d=np.array([row["event"] for row in rows])
    x-=np.average(x,weights=b-a)
    beta=fit["shape"]
    coef=fit["effects"][0]["coef"]
    lam=fit["lambda_centered"]

    def full(k,c,l):
        rate=l*np.exp(x*c)
        return d@np.log(rate*k*b**(k-1))-rate@(b**k-a**k)

    assert fit["log_likelihood"]==pytest.approx(full(beta,coef,lam))
    params=np.array([beta,coef,lam])
    for h in np.eye(3)*1e-7:
        assert abs((full(*(params+h))-full(*(params-h)))/2e-7)<1e-4


def test_gap_resets_only_on_event():
    rows=[dict(subject="A",start=0,stop=3,event=1,values=["1"]),
          dict(subject="A",start=3,stop=4,event=0,values=["2"]),
          dict(subject="A",start=4,stop=8,event=1,values=["3"]),
          dict(subject="B",start=0,stop=1,event=1,values=["2"]),
          dict(subject="B",start=1,stop=2,event=1,values=["1"])]
    _,left,right,counts=r._risk_sets(study("pwp_gap",rows).rows,"pwp_gap")[1]
    assert list(counts)==[1,1]
    assert list(left)==[0,1,0]
    assert list(right)==[1,2,1]
