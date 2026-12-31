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


def test_sys_nhpp_transient(monkeypatch):
    """2/3 with minimal repairs. Independent interval-overlap reference in docs."""
    monkeypatch.setattr(engine.BlockNode, "fit", weibull)
    canvas, blocks, gates = fixture()
    for block in blocks[:2]:
        block.update(repair_policy="minimal_repair", repair_effectiveness_q=1.)
    raw = compile_canvas(canvas, blocks, gates)
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setattr(main, "_load_graph_or_400", lambda s: raw)
    monkeypatch.setattr(main.db, "get_canvas", lambda s: canvas)
    response = TestClient(main.app).get("/systems/SYS_NHPP/simulate", params=dict(
        T_missao=240, n_sim=6000, n_points=24, n_workers=1, seed=42, confidence=.95))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["A_mean_ci"][0] < data["A_mean"] < data["A_mean_ci"][1]
    a, b, c = data["blocks"]
    assert [a["name"], b["name"], c["name"]] == list("abc")
    assert a["initial_operating_age"] == pytest.approx(sum(blocks[0]["ttf"]))
    assert b["initial_operating_age"] == pytest.approx(sum(blocks[1]["ttf"]))
    assert c["enf"] <= 1 and c["availability_curve"][-1] < .003
    assert data["availability_final"] == pytest.approx(.798, abs=.025)
    assert data["mission_success"] == pytest.approx(.0314, abs=.011)
    assert data["mission_success"] == pytest.approx(data["uninterrupted_runs"]/6000, abs=1e-6)
    assert data["A_mean"] > data["availability_final"] + .06
    assert data["ENF_system"] == pytest.approx(sum(i["system_stops"] for i in data["blocks"]), abs=.0001)
    assert data["ENF_system"] < data["enf_individual"]
    assert data["R_mean"] == sorted(data["R_mean"], reverse=True)
    for j,(up,success) in enumerate(zip(data["A_mean_curve"],data["R_mean"])):
        assert success <= up
        assert up == pytest.approx(vote(*(i["availability_curve"][j] for i in data["blocks"])), abs=.02)
        for key,v,suffix in [("A",up,"_curve"),("R",success,"")]:
            assert data[key+"_p_lo"+suffix][j] <= v <= data[key+"_p_hi"+suffix][j]


def test_recovery_between_checkpoints(monkeypatch):
    from rbd import engine_sim as sim
    # Failure at 2 h and recovery at 3 h are both invisible at 5 h and 10 h.
    waits = iter([2., 20.])
    ages = []
    def wait(age, *args):
        ages.append(age)
        return next(waits)
    monkeypatch.setattr(sim, "_crow_wait", wait)
    spec = sim._BlockSpec(name="x", repairable=True, failure_process="crow_amsaa",
                          repair_process="fixed_mttr", repair_mean=1., initial_age=30.,
                          repair_policy="minimal_repair", repair_effectiveness_q=1.)
    raw = dict(root_gate={"name":"g"}, gates={"g":dict(type="series",
               children=[dict(name="x",kind="block")])})
    out = sim._run_chunk((1,[spec],raw,["x"],10.,[5.,10.],42))
    assert ages == [30.,32.]
    assert out["avail"].all() and out["sys_fail"].all()
    assert out["uptime"][0] == 9 and out["stop_counts"][0] == 1


def test_crow_beta_one_against_two_state_solution():
    from rbd.engine_sim import _BlockSpec, _run_chunk
    spec = _BlockSpec(name="x", repairable=True, failure_process="crow_amsaa",
                      repair_process="fitted_ttr", repair_mean=10, initial_age=300,
                      crow_beta=1., crow_lambda=.1, repair_policy="minimal_repair")
    raw = dict(root_gate={"name":"g"}, gates={"g":dict(type="series",
               children=[dict(name="x",kind="block")])})
    times = [1.,5.,10.,20.]
    out = _run_chunk((15000,[spec],raw,["x"],20.,times,87))
    for j,t in enumerate(times):
        assert out["avail"][:,j].mean() == pytest.approx(.5+.5*exp(-.2*t),abs=.015)
        assert 1-out["sys_fail"][:,j].mean() == pytest.approx(exp(-.1*t),abs=.015)


def test_sys_nhpp_bco_objectives(monkeypatch):
    from rbd import bco_ram
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setattr(bco_ram, "SCREEN", 300)
    monkeypatch.setattr(bco_ram, "VALIDATE", 2000)
    monkeypatch.setattr(engine.BlockNode, "fit", weibull)
    monkeypatch.setattr(engine, "fit_best", lambda *_: (
        Distribution("weibull", dict(beta=3.4179, eta=130.3896), 0), [], False))
    canvas, blocks, gates = fixture()
    for block, cost in zip(blocks, [2000, 1000, 3500]):
        if block["repairable"]:
            block.update(repair_policy="minimal_repair", repair_effectiveness_q=1.)
        block.update(catalog=dict(revision=1, alternatives=[dict(
            name="Retrofit "+block["name"], ci=cost, model="exponential", params={"lambda_":.0002})]))
    raw = compile_canvas(canvas, blocks, gates)
    monkeypatch.setattr(main, "_load_graph_or_400", lambda s: raw)
    monkeypatch.setattr(main, "_canvas_analysis_raw", lambda s, r: r)
    monkeypatch.setattr(main.db, "list_blocks", lambda s: blocks)
    client = TestClient(main.app)
    url = "/systems/SYS_NHPP/bco"
    data = dict(hours=240, target=.90, mode="portfolio", revisions=dict.fromkeys("abc", 1))
    for metric, expected, cost in [
        ("reliability", .001381, 3000), ("availability", .80, 2000),
        ("availability_mean", .898, 1000), ("continuity", .033, 3000)
    ]:
        response = client.post(url, json=dict(data, objective=metric))
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["objective"] == metric
        assert result["initial"] == pytest.approx(expected, abs=.00001 if metric=="reliability" else .03)
        assert result["cost"] == cost
        assert result["achieved"] >= data["target"]
        if metric != "reliability":
            assert result["interval"][0] >= data["target"]
        else:
            assert client.post(url, json=data).json() == result
    assert client.post(url, json=dict(data, objective="invalid")).status_code == 422
    maintenance = dict(hours=240, target=.99, ages=dict(a=230,b=170,c=0), objective="continuity")
    result = client.post(url, json=maintenance).json()
    assert result["method"] == "unconfirmed" and not result["plan"]
    maintenance.update(target=.5, objective="availability")
    assert client.post(url, json=maintenance).json()["cost"] == 0


def test_ram_bee_budget():
    import numpy as np
    from rbd.bco_ram import _candidates, LIMIT
    def search():
        return _candidates([2]*10, sum, np.random.default_rng(42))
    plans = search()
    assert plans == search()
    assert 2 < len(plans) <= LIMIT
    assert (0,)*10 in plans and (1,)*10 in plans
