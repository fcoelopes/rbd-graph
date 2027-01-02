"""Individual-event examples from ReliaSoft Crow-AMSAA (NHPP).

https://help.reliasoft.com/reference/reliability_growth_and_repairable_system_analysis/rg_rsa/crow-amsaa_nhpp.html
"""
import math

import pytest
from fastapi.testclient import TestClient

from rbd.main import app
from rbd.rga import Study, analyze


def test_reliasoft_design_goal_with_tied_times():
    times = [2.6,16.5,16.5,17,21.4,29.1,33.3,56.5,63.1,70.6,73,77.7,93.9,95.5,98.1,101.1,132,142.2,147.7,149,167.2,190.7,193,198.7,251.9,282.5,286.1]
    result = analyze(Study(mode="goal", events=times, end=300, target=10))
    assert result["result"]["lower"] == pytest.approx(10.8170, abs=.00005)
    assert result["result"]["demonstrated"]
    assert result["result"]["remaining"] == 0
    other = analyze(Study(mode="goal", events=times, end=300, target=12))
    assert other["result"]["status"] == "met"
    assert not other["result"]["demonstrated"]


def test_reliasoft_change_of_slope_multiple_mle():
    times = [7.8,15,17.6,25.3,47.5,54,54.5,56.4,63.6,72.2,99.2,99.6,100.3,102.5,112,112.2,120.9,121.9,125.5,133.4,151,163,174.5,177.4,191.6,192.7,213,244.8,249,250.8,260.1,273.1,274.7,282.8,285,315.4,317.1,320.6,324.5,324.9,342,350.2,355.2,364.6,364.9,366.3,379.4,389,394.9,395.2,430.2,445.7,475.9,490.1,535,580.3,610.6,640.5]
    result = analyze(Study(mode="slope", events=times, end=660, change=400))["result"]
    assert (result["n1"], result["n2"]) == (50, 8)
    for key,beta,scale in [("before",1.0359,.1008),("after",.2971,8.4304)]:
        assert result[key]["beta"] == pytest.approx(beta,abs=.00005)
        assert result[key]["scale"] == pytest.approx(scale,abs=.00005)


def test_reliasoft_gap_analysis():
    times = [0.5,0.6,10.7,16.6,18.3,19.2,19.5,25.3,39.2,39.4,43.2,44.8,47.4,65.7,88.1,97.2,104.9,105.1,120.8,195.7,217.1,219,257.5,260.4,281.3,283.7,289.8,306.6,328.6,357,371.7,374.7,393.2,403.2,466.5,500.9,501.5,518.4,520.7,522.7,524.6,526.9,527.8,533.6,536.5,542.6,543.2,545,547.4,554,554.1,554.2,554.8,556.5,570.6,571.4,574.9,576.8,578.8,583.4,584.9,590.6,596.1,599.1,600.1,602.5,613.9,616,616.2,617.1,621.4,622.6,624.7,628.8,642.4,684.8,731.9,735.1,753.6,792.5,803.7,805.4,832.5,836.2,873.2,975.1]
    study = analyze(Study(mode="gaps", events=times, end=1000, gaps=[(500,625)]))
    result = study["result"]
    assert study["baseline"]["beta"] == pytest.approx(.7597, abs=.00005)
    assert (result["excluded"],result["retained"]) == (38,48)
    assert result["model"]["beta"] == pytest.approx(.5596,abs=.00005)
    assert result["model"]["scale"] == pytest.approx(1.1052,abs=.00005)
    assert result["missing"][0]["expected"] == pytest.approx(4.76135)
    clean = [t for t in times if not 500 < t <= 625]
    missing = analyze(Study(mode="gaps", events=clean, end=1000, gaps=[(500,625)]))
    assert missing["result"]["model"] == result["model"]


def test_duane_exact_line_and_comparison():
    result = analyze(Study(mode="duane", events=[1,4,9,16], end=25))
    d = result["result"]
    assert d["alpha"] == pytest.approx(.5)
    assert d["b"] == pytest.approx(1)
    assert d["r2"] == pytest.approx(1)
    assert d["instantaneous"] == pytest.approx(10)
    assert d["cumulative"] == pytest.approx(5)
    assert d["alpha"] != pytest.approx(1-result["baseline"]["beta"])


def test_goal_crossing_and_unreachable():
    args = dict(mode="goal",events=[1,4,9,16],target=20)
    r = analyze(Study(**args))
    beta = r["baseline"]["beta"]
    t = r["result"]["crossing"]
    assert r["baseline"]["mtbf"]*(t/16)**(1-beta) == pytest.approx(20)
    assert r["result"]["remaining"] == pytest.approx(t-16)
    assert analyze(Study(**args,frozen=True))["result"]["status"] == "unreachable"
    args["events"] = [10,11,12,13]
    assert analyze(Study(**args))["result"]["crossing"] is None


def test_multiple_gaps_preserve_age_and_boundaries():
    result = analyze(Study(mode="gaps",events=[1,2,3,5,8,10,14,23],
                           gaps=[(8,10),(2,5)]))["result"]
    assert result["observed_hours"] == 18
    assert result["excluded"] == 3
    assert result["retained"] == 5
    assert math.isclose(sum(x["expected"] for x in result["missing"])+5,result["model"]["count"])


@pytest.mark.parametrize("fields", [
    dict(mode="goal",target=0), dict(mode="goal",target=2,confidence=1),
    dict(mode="slope",change=20),dict(mode="slope",change=1),
    dict(mode="gaps",gaps=[(1,6),(5,8)]),dict(mode="gaps",gaps=[(1,10)]),
    dict(mode="gaps",gaps=[(8,7)]),dict(mode="gaps",gaps=[]),
    dict(mode="duane",end=9), dict(mode="duane",gaps=[(2,3)]),
    dict(mode="duane",events=[4,2,3]),dict(mode="duane",events=[0,1]),
])
def test_invalid_study_returns_422(fields):
    response = TestClient(app).post("/systems/analysis/rga",json={"events":[1,3,4,7,10],**fields})
    assert response.status_code == 422


def test_study_api_without_system_or_repair_times():
    response = TestClient(app).post("/systems/analysis/rga",json=dict(mode="duane", events=[1,2,3]))
    assert response.status_code == 200
    assert response.json()["result"]["r2"] is None
