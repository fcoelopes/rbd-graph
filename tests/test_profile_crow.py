import math
import pytest
import numpy as np
from fastapi.testclient import TestClient
from scipy.stats import chi2

from rbd import engine, main
from rbd.models import Distribution
from rbd.profile import Profile, Likelihood
from rbd.confidence import crow_bounds
from test_sys_nhpp import fixture, compile_canvas


def test_exponential_profile_with_suspensions():
    block = engine.BlockNode("e",[1,2,3],suspended=[4,5],
                             dist=Distribution("exponential",{"lambda_":.2},0))
    block.dist._mle=True
    fit=Profile([Likelihood(block)],chi2.ppf(.95,1)/2)
    for p in fit.interval(9,"R"):
        rate=-math.log(p)/9
        assert 2*(15*(rate-.2)-3*math.log(rate/.2)) == pytest.approx(3.84145882,abs=1e-5)


@pytest.mark.parametrize("kind",["normal","lognormal","weibull"])
def test_lr_lifetime(kind):
    x=np.array([1.,2.,3.,4.,5.,6.])
    if kind=="weibull":
        from scipy.stats import weibull_min
        b,_,scale=weibull_min.fit(x,floc=0)
        params=dict(beta=b,eta=scale)
    elif kind=="normal":
        params=dict(mu=x.mean(),sigma=x.std())
    else:
        params=dict(mu_ln=np.log(x).mean(),sigma_ln=np.log(x).std())
    node=engine.BlockNode("C",x.tolist(),dist=Distribution(kind,params,0))
    node.dist._mle=True
    fit=Profile([Likelihood(node)],chi2.ppf(.95,1)/2)
    for metric,point in [("R",node.R(3)),("rate",node.dist.hazard(3))]:
        low,high=fit.interval(3,metric)
        assert 0 < low < point < high


@pytest.mark.parametrize("age,beta,expected",[
    (592,1.5126580884988,[.32971873,2.65237730]),
    (430,1.011431775017056,[.22046489,1.77349971])])
def test_sys_nhpp_five_event_pivots(age,beta,expected):
    # Reconstruct sufficient statistics, not the unknown original event times.
    times=age*np.exp(-np.arange(4,-1,-1)*.5/beta)
    block=engine.RepairableBlockNode("item",np.diff(np.r_[0,times]).tolist(),[1,2])
    block.model=engine.fit_crow_amsaa(block.ttf)
    assert block.model.beta==pytest.approx(beta)
    assert crow_bounds(block,.025)["beta"]==pytest.approx(expected)
    block.observation_end=age+100
    block.model=engine.fit_crow_amsaa(block.ttf,block.exposure)
    fixed=crow_bounds(block,.05)
    assert fixed["termination"]=="time"
    assert block.model.beta==pytest.approx(5/np.log((age+100)/times).sum())
    assert fixed["beta"][0]==pytest.approx(chi2.ppf(.05,10)*block.model.beta/10)


def test_sys_nhpp_profile_api(monkeypatch):
    monkeypatch.setenv("AUTH_REQUIRED","false")
    canvas,blocks,gates=fixture()
    blocks[2]["ttf"]=[55,78,84,96,101,118,125,130,143,160,170,180]
    raw=compile_canvas(canvas,blocks,gates)
    monkeypatch.setattr(main,"_load_graph_or_400",lambda s:raw)
    monkeypatch.setattr(main.db,"get_canvas",lambda s:canvas)
    client=TestClient(main.app)
    url="/systems/SYS_NHPP/confidence"
    def call(**settings):
        r=client.post(url,json=dict(t=120,**settings))
        assert r.status_code==200,r.text
        return r.json()
    fisher=call()
    lr=call(method="lr")
    assert fisher["R"]==lr["R"]==pytest.approx(.21338223,abs=.0001)
    assert lr["confidence"]["R"]==pytest.approx([.00061294,.772014],abs=.001)
    assert lr["confidence"]["availability"]==pytest.approx([.733036,.98312],abs=.001)
    assert all(p[2] is not None for p in lr["confidence"]["curve"])
    for row in lr["blocks_nr"]+lr["blocks_r"]:
        assert all(pair[0] is not None for pair in row["confidence"]["bands"])
    lower=call(level=.95,side="lower")
    symmetric=call(level=.90)
    assert lower["confidence"]["R"][0]==pytest.approx(symmetric["confidence"]["R"][0])
    timed=call(exposures={"a":300},level=.99,side="upper")
    assert timed["R"]!=lr["R"]
    assert next(b for b in timed["blocks_r"] if b["name"]=="a")["confidence"]["crow"]["exposure"]==300
    for bad in [dict(method="invalid"),dict(level=1),dict(exposures={"a":1}),dict(exposures={"c":300})]:
        assert client.post(url,json=dict(t=120,**bad)).status_code==422


def test_sys_nhpp_export_at_operating_ages():
    # Exported conditional mission, unlike /calc which starts C at age zero.
    from rbd.bco import Fitted, survival
    leaves=[]
    for age,beta in [(592,1.5126580884988),(430,1.011431775017056)]:
        times=age*np.exp(-np.arange(4,-1,-1)*.5/beta)
        b=engine.RepairableBlockNode(str(age),np.diff(np.r_[0,times]).tolist(),[1,2])
        b.model=engine.fit_crow_amsaa(b.ttf)
        leaves.append(b.R(120))
    params={"beta":3.417924951610892,"eta":130.38964480254964}
    c=Fitted("c",100,None,0,"weibull",params)
    leaves.append(survival(c,120,1))
    assert engine.GateNode("vote","koon",2)._combine(leaves)==pytest.approx(.04993560118026768)
