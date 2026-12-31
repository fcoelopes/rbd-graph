import math

import numpy as np
import pytest

from rbd import confidence as ci, engine
from rbd.models import Distribution
from test_sys_nhpp import fixture, compile_canvas


def test_real_fit_nhpp_bounds():
    canvas, blocks, gates = fixture()
    blocks[2]["ttf"] = [55,78,84,96,101,118,125,130,143,160,170,180]
    result = engine.calc("SYS_NHPP",compile_canvas(canvas,blocks,gates),120)
    data = result.model_dump(mode="json")
    bounds = data["confidence"]
    for key in ("R","F","availability"):
        assert 0 <= bounds[key][0] < data[key] < bounds[key][1] <= 1
    assert bounds["F"][0] == pytest.approx(1-bounds["R"][1])
    assert bounds["curve"][20][2] == pytest.approx(bounds["R"])
    for b in data["blocks_r"]+data["blocks_nr"]:
        assert len(b["confidence"]["bands"]) == len(b["life_curve"]) == 81
        assert b["confidence"]["bands"][0][0] == [1,1]
        assert b["confidence"]["R"][0] <= b["R_t"] <= b["confidence"]["R"][1]


def test_vote_delta():
    gate = engine.GateNode("vote","koon",2, [engine.BlockNode(i,[]) for i in "abc"])
    p,v = ci._system(gate,dict(a=(.5,.01),b=(.6,.02),c=(.7,.03)))
    assert p == pytest.approx(.65)
    assert v == pytest.approx(.46**2*.01+.5**2*.02+.5**2*.03)


def test_exponential_variance():
    b = engine.BlockNode("a",[1,2,3],dist=Distribution("exponential",dict(lambda_=.5),0))
    b.dist._mle = True
    r,v,h,w = ci._leaf(b,np.linalg.inv(ci._information(b)),2.)
    assert v == pytest.approx(math.exp(-2)/3)
    assert w == pytest.approx(.25/3)
    b.dist._mle = False
    with pytest.raises(ValueError):
        ci._information(b)


@pytest.mark.parametrize("kind,params",[
    ("weibull",dict(beta=2.,eta=4.)), ("normal",dict(mu=3.,sigma=2.)),
    ("lognormal",dict(mu_ln=1.,sigma_ln=.6))])
def test_censored_information(kind,params):
    b = engine.BlockNode("a",[1,2,3,4,5],suspended=[4,6],dist=Distribution(kind,params,0))
    b.dist._mle = True
    info = ci._information(b)
    assert np.linalg.eigvalsh(info).min()>0
    b.suspended=[]
    assert not np.allclose(info,ci._information(b))
