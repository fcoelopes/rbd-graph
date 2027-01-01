import math

import pytest

import rbd.lifetime as life
from rbd.engine import BlockNode, GateNode
from rbd.models import Distribution


@pytest.fixture
def root(monkeypatch):
    dist = Distribution("weibull", {"eta": 100, "beta": 2}, 0)
    gate = GateNode("S", "series", children=[BlockNode(n, [], dist=dist) for n in "AB"])
    monkeypatch.setattr(life, "build_tree_analytic", lambda raw: gate)
    return gate


def test_series(root):
    system, block, _ = life.lifetime({}, 50, 50, 10)["rows"]
    assert system["survival"] == pytest.approx(math.exp(-1.5))
    assert block["failure"] == pytest.approx(1 - math.exp(-.75))
    assert block["bx"] == pytest.approx(100 * math.sqrt(-math.log(.9)))
    assert root.R(system["bx"]) == pytest.approx(.9)


def test_parallel(root):
    root.gate_type = "parallel"
    system = life.lifetime({}, 0, 100, 50)["rows"][0]
    assert system["failure"] == pytest.approx((1-math.exp(-1))**2)
    assert root.R(system["bx"]) == pytest.approx(.5)


def test_zero_survival(root):
    row = life.lifetime({}, 5000, 1, 10)["rows"][0]
    assert row["survival"] is row["failure"] is None
    assert row["bx"] > 0


@pytest.mark.parametrize("args", [(-1,1,10),(0,0,10),(0,1,0),(0,1,100)])
def test_bounds(args):
    with pytest.raises(ValueError):
        life.lifetime({}, *args)


def test_fitted_mission():
    raw = {"root_gate": {"name": "S"}, "gates": {"S": {"type": "series", "children": [
        {"kind": "block", "name": "A", "ttf": [15, 21, 35, 47, 54, 68, 82, 109, 149, 230]}
    ]}}}
    result = life.lifetime(raw, 10, 30, 10)
    curve = life.build_tree_analytic(raw)
    row = result["rows"][0]
    assert row["survival"] == pytest.approx(curve.R(40) / curve.R(10))
    assert curve.R(row["bx"]) == pytest.approx(.9)
