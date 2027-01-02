"""ReliaSoft, Crow Extended, Test-Fix-Find-Test example, T = 400 hours."""
import pytest
from fastapi.testclient import TestClient

from rbd.main import app
from rbd.crow_extended import ExtendedStudy, analyze_extended

PATH = "/systems/analysis/rga/extended"


def sample():
    times = [0.7,3.7,13.2,15,17.6,25.3,47.5,54,54.5,56.4,63.6,72.2,99.2,99.6,100.3,102.5,112,112.2,120.9,121.9,125.5,133.4,151,163,164.7,174.5,177.4,191.6,192.7,213,244.8,249,250.8,260.1,263.5,273.1,274.7,282.8,285,304,315.4,317.1,320.6,324.5,324.9,342,350.2,355.2,364.6,364.9,366.3,373,379.4,389,394.9,395.2]
    codes = "BC17 BC17 BC17 BD1 BC18 BD2 BD3 BD4 BC19 BD5 A BD5 BC20 BD6 BD7 A BD8 BC21 BD2 BC22 BD9 BD10 BC23 BC24 BD9 BC25 BD10 BC26 BD11 A A BD12 A BD1 BD8 A BD6 BC27 BD13 BD9 BD4 A A BD12 BD10 BD5 BD3 BC28 BD10 A BD2 BD8 BD14 BD15 A BD16".split()
    factors = [0.67,0.72,0.77,0.77,0.87,0.92,0.5,0.85,0.89,0.74,0.7,0.63,0.64,0.72,0.69,0.46]
    modes = [dict(code=c, kind=c.rstrip("0123456789"),
                  fef=factors[int(c[2:])-1] if c.startswith("BD") else None)
             for c in sorted(set(codes))]
    return dict(events=times, codes=codes, modes=modes, end=400)


def test_published_results_and_global_estimator():
    data = sample()
    response = TestClient(app).post(PATH,json=data)
    assert response.status_code == 200
    r = response.json()
    assert r["counts"]["BD"] == 32 and r["bd_unique"] == 16
    assert r["beta"] == pytest.approx(.91026, abs=.000005)
    assert r["bd_beta"] == pytest.approx(.74715, abs=.000005)
    assert r["mean_fef"] == pytest.approx(.72125)
    assert r["removed_rate"] == pytest.approx(.06045)
    assert r["demonstrated_mtbf"] == pytest.approx(7.84708, abs=.000005)
    assert r["projected_mtbf"] == pytest.approx(11.29418, abs=.000005)
    assert r["potential_mtbf"] > r["projected_mtbf"]
    mle = analyze_extended(ExtendedStudy(**data,estimator="mle"))
    assert mle["beta"] == pytest.approx(r["beta"]*56/55)
    assert mle["discovery_rate"] == r["discovery_rate"]


def test_repeated_modes_and_unequal_effectiveness():
    r = analyze_extended(ExtendedStudy(
        events=[1,2,4,6,7,8], codes=["X","Y","X","A","X","Y"], end=10,
        modes=[dict(code="X",kind="BD",fef=0),dict(code="Y",kind="BD",fef=1),
               dict(code="A",kind="A")]))
    assert r["estimator"] == "hpp"
    assert r["demonstrated_rate"] == pytest.approx(.6)
    assert r["mean_fef"] == .5
    assert r["potential_rate"] == pytest.approx(.4)
    assert r["projected_rate"] == pytest.approx(.4+.5*r["discovery_rate"])
    assert r["modes"][0]["events"] == 3


@pytest.mark.parametrize("kind",["A","BC"])
def test_no_delayed_actions(kind):
    r = analyze_extended(ExtendedStudy(events=[2,6,8,15],codes=["X"]*4,
                                      modes=[dict(code="X",kind=kind)]))
    assert r["projected_mtbf"] == r["demonstrated_mtbf"]
    assert r["mean_fef"] is None and r["discovery_rate"] == 0


def test_terminal_first_discovery_and_zero_fef():
    data = dict(events=[1,2,3,10],codes=["a","b","a","c"],
                modes=[dict(code=c,kind="BD",fef=0) for c in "abc"])
    a = analyze_extended(ExtendedStudy(**data))
    b = analyze_extended(ExtendedStudy(**data,end=10))
    assert b["bd_beta"] == pytest.approx(2*a["bd_beta"])
    assert a["gain_percent"] == 0


def test_perfect_actions_do_not_erase_undiscovered_modes():
    r = analyze_extended(ExtendedStudy(events=[1,2,3],end=20,codes=list("aba"),
                                      modes=[dict(code=c,kind="BD",fef=1) for c in "ab"]))
    assert r["potential_mtbf"] is None
    assert r["projected_rate"] == pytest.approx(r["discovery_rate"])
    assert r["warnings"]


@pytest.mark.parametrize("change", [
    {"codes":["X"]}, {"events":[2,1,4]}, {"end":3}, {"events":[0,1,2]},
    {"modes":[dict(code="X",kind="BD")]},
    {"modes":[dict(code="X",kind="BD",fef=-1)]},
    {"modes":[dict(code="X",kind="BD",fef=1.01)]},
    {"modes":[dict(code="X",kind="BC",fef=.5)]},
    {"modes":[dict(code="X",kind="BD",fef=.5)]},
    {"modes":[dict(code="X",kind="A")]*2},
    {"modes":[dict(code="Y",kind="BC")]},
])
def test_invalid_study_rejected(change):
    data = dict(events=[1,2,4],codes=["X"]*3,modes=[dict(code="X",kind="BC")])
    assert TestClient(app).post(PATH,json={**data,**change}).status_code == 422
