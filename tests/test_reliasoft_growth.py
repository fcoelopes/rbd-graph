"""ReliaSoft Crow-AMSAA NHPP, Development Test Data, 22 failures."""
import math
import numpy as np
import pytest
from rbd import engine
from rbd.models import BlockCreate, BlockUpdate
from rbd.engine_sim import _build_block_specs

EVENTS = [2.7,10.3,12.5,30.6,57,61.3,80,109.5,125,128.6,143.8,167.9,229.2,296.7,320.6,328.2,366.2,396.7,421.1,438.2,501.2,620]
TBF = np.diff([0]+EVENTS).round(1).tolist()


def graph(repairs=()):
    block = dict(kind='block',name='A',model_type='repairable_crow',ttf=TBF,
                 repair_times=list(repairs))
    return dict(root_gate=dict(name='G'),gates={'G':dict(type='series',children=[block])})


def test_reliasoft():
    raw = graph()
    result = engine.calc('test', raw, 24, level=.9)
    result.model_dump_json()
    row = result.blocks_r[0]
    metrics = row.metrics
    assert metrics.beta == pytest.approx(.614210, abs=1e-6)
    assert metrics.lambda_ == pytest.approx(.423942, abs=1e-6)
    assert metrics.mttf_at_t == pytest.approx(45.883, abs=.001)
    assert metrics.expected_failures == pytest.approx(22)
    assert result.R == pytest.approx(math.exp(-22*((644/620)**.6142104-1)))
    assert result.availability is metrics.availability is metrics.mttr is None
    assert 'availability' not in row.confidence
    crow = row.confidence['crow']
    assert crow['exposure'] == pytest.approx(620)
    g = crow['growth']
    assert g['cumulative_rate'] == pytest.approx(22/620)
    assert g['curves']['current'][-1][1] == pytest.approx(1/45.883)
    assert g['beta_corrected'] == pytest.approx(metrics.beta*20/22)
    assert 0 < g['cvm_p'] <= 1
    assert 0 <= g['trend_p'] <= 1
    assert engine.summary('test', raw, 24).root.R_t == pytest.approx(result.R)
    with pytest.raises(ValueError, match='MTTR'):
        _build_block_specs(raw)


def test_fixed_and_time():
    result = engine.calc('test',graph([5]),24,exposures={'A':700})
    b = result.blocks_r[0]
    assert b.metrics.beta == pytest.approx(22/sum(math.log(700/t) for t in EVENTS))
    assert b.metrics.mttr == 5
    assert b.confidence['crow']['termination'] == 'time'
    assert result.availability == pytest.approx(1/(1+5*b.metrics.intensity_at_t))
    with pytest.raises(ValueError):
        engine.calc('test',graph(),24,exposures={'A':600})


@pytest.mark.parametrize('cls',[BlockCreate,BlockUpdate])
def test_optional_repair(cls):
    b = cls(name='A',model_type='repairable_crow',ttf=TBF)
    assert b.repair_process == 'unknown'


def test_grouped_and_multiple():
    from rbd.growth import GrowthSample, pooled_fit
    result = pooled_fit(GrowthSample(mode="multiple", rows=[[620]+EVENTS]*2))
    assert result['beta'] == pytest.approx(.6142104)
    assert result['lambda_'] == pytest.approx(.4239422)
    grouped = pooled_fit(GrowthSample(mode='grouped', rows=[[10,2],[20,6]]))
    assert grouped['beta'] == pytest.approx(2)
    assert grouped['lambda_'] == pytest.approx(.02)
    for rows in ([[10,2]], [[10,2],[5,3]], [[10,1.5],[15,3]]):
        with pytest.raises(ValueError):
            pooled_fit(GrowthSample(mode='grouped', rows=rows))


@pytest.mark.parametrize("cls",[BlockCreate, BlockUpdate])
def test_tte_and_tbf_equivalence(cls):
    block = cls(name="A", model_type="repairable_crow", time_format="tte", ttf=EVENTS)
    assert block.ttf == pytest.approx(TBF)
    assert "time_format" not in block.model_dump()
    assert cls(**block.model_dump()).ttf == block.ttf
    assert engine.fit_crow_amsaa(block.ttf).beta == pytest.approx(.6142104)
    for times in ([1,1],[2,1],[1,float("inf")]):
        with pytest.raises(ValueError):
            cls(name="A",model_type="repairable_crow",time_format="tte",ttf=times)


def test_partial_repair_history():
    raw = graph()
    children = raw['gates']['G']['children']
    children.append(dict(children[0],name='B',repair_times=[2]))
    result = engine.calc('test',raw,24)
    assert result.availability is None
    assert result.R == pytest.approx(engine.calc('one',graph(),24).R**2)
    rows = {r.name:r for r in result.blocks_r}
    assert rows['B'].metrics.availability is not None
    assert rows['A'].metrics.availability is None
    assert rows['A'].confidence['crow']['growth']['forecast'][-1][1] == pytest.approx(22*(1.5**.6142104-1))


def test_crow_ci_and_repair_independence():
    from rbd.diagram import collect_diagram_metrics
    raw = graph()
    no_repair = engine.calc("S",raw,24,level=.9)
    with_repair = engine.calc("S",graph([2,3,4,5,6,7]),24,level=.9)
    assert with_repair.R == pytest.approx(no_repair.R)
    assert with_repair.availability is not None
    crow = no_repair.blocks_r[0].confidence['crow']
    assert crow['cumulative_rate'] == pytest.approx([.02402,.04878],abs=.00002)
    metrics, reliability = collect_diagram_metrics(raw,24)
    assert metrics['A']['availability'] is None
    assert reliability == pytest.approx(no_repair.R)


@pytest.mark.parametrize('end',[None,620,700])
def test_saved_observation_end(end):
    raw = graph([4])
    child = raw['gates']['G']['children'][0]
    saved = BlockCreate(name='A', model_type='repairable_crow', ttf=TBF,
                        repair_times=[4], observation_end=end)
    child.update(BlockUpdate(**saved.model_dump()).model_dump())
    response = engine.calc("S",raw,24)
    row = response.blocks_r[0]
    crow = row.confidence["crow"]
    assert crow["termination"] == ("failure" if end is None else "time")
    T = end or 620
    assert crow["exposure"] == pytest.approx(T)
    beta = 22/sum(math.log(T/t) for t in EVENTS)
    assert row.metrics.beta == pytest.approx(beta)
    assert response.R == pytest.approx(math.exp(-22*((1+24/T)**beta-1)))
    assert _build_block_specs(raw)[0].initial_age == pytest.approx(T)
    assert row.metrics.mttf_at_t == pytest.approx(T/(22*beta))
    assert engine.calc("S",raw,24,exposures={"A":750}).blocks_r[0].confidence["crow"]["exposure"] == 750
    assert child["observation_end"] == end


@pytest.mark.parametrize("cls",[BlockCreate,BlockUpdate])
def test_invalid_observation_end(cls):
    for end in [0, 600, -5, float("inf")]:
        with pytest.raises(ValueError):
            cls(name="A",model_type="repairable_crow",ttf=EVENTS,time_format="tte",observation_end=end)
    with pytest.raises(ValueError):
        cls(name="A",model_type="non_repairable",ttf=TBF,observation_end=700)


def test_crow_observation_api_round_trip(monkeypatch):
    from fastapi.testclient import TestClient
    from rbd import db, main
    stored = {}
    def create(system, name, *args, **kwargs):
        stored.update(name=name, system=system, ttf=args[0], suspended=[], repairable=True,
                      repair_times=[], model_type="repairable_crow", feasibility=.5, r_max=1,
                      observation_end=kwargs["observation_end"], crow_scenario=kwargs["crow_scenario"])

    def update(system, name, data):
        stored.update(data)
        return stored

    monkeypatch.setattr(db, "system_exists", lambda _: True)
    monkeypatch.setattr(db, "block_exists", lambda *args: bool(stored))
    monkeypatch.setattr(db, "create_block", create)
    monkeypatch.setattr(db, "update_block", update)
    monkeypatch.setattr(db, "list_blocks", lambda _: [stored])
    api = TestClient(main.app)
    path = "/systems/S/blocks"
    payload = dict(name="A",model_type="repairable_crow",ttf=TBF)
    assert api.post(path,json=dict(payload,observation_end=700,crow_scenario="rga_frozen")).json()["observation_end"] == 700
    assert api.patch(path+"/A",json=payload).json()["observation_end"] == 700
    assert api.patch(path+"/A",json=dict(payload,observation_end=600)).status_code == 422
    assert api.get(path).json()[0]["observation_end"] == 700
    assert api.patch(path+"/A",json=dict(payload,observation_end=None)).status_code == 200
    assert api.get(path).json()[0]["observation_end"] is None
    assert api.get(path).json()[0]["crow_scenario"] == "rga_frozen"
    assert api.patch(path+"/A",json=dict(payload,crow_scenario="operational")).json()["crow_scenario"] == "operational"
    assert api.patch(path+"/A",json=dict(payload,crow_scenario="unknown")).status_code == 422


def test_published_crow_limits_and_corrected_cvm():
    crow = engine.calc("S", graph(), 24, level=.9).blocks_r[0].confidence["crow"]
    assert crow["mtbf"] == pytest.approx([30.7445,84.7972], abs=.0001)
    assert crow["intensity"] == pytest.approx([.01179,.03253], abs=.000005)
    assert crow["intensity_bonferroni"] == pytest.approx([.00807054,.04464911], abs=1e-8)
    assert crow["intensity_fisher"] == pytest.approx([1/75.341928,1/27.942609])
    g = crow["growth"]
    assert g["handbook_df"] == 42
    assert g["trend_p"] == pytest.approx(.005875230279)
    assert g["cvm_crow"] == pytest.approx(.04928067145)
    assert g["cvm"] == pytest.approx(.06100168094)
    assert g["cvm_critical"]["0.05"] == pytest.approx(.2171)
    assert g["cvm_interpolated"]


@pytest.mark.parametrize("fixed", [False, True])
def test_handbook_laplace_and_termination(fixed):
    from scipy.stats import norm
    raw = graph()
    if fixed:
        raw["gates"]["G"]["children"][0]["observation_end"] = 620
    g = engine.calc("S",raw,12).blocks_r[0].confidence["crow"]["growth"]
    times = EVENTS if fixed else EVENTS[:-1]
    m = len(times)
    z = (sum(times)/m-310)/(620/math.sqrt(12*m))
    assert g["laplace_z"] == pytest.approx(z)
    assert g["laplace_p"] == pytest.approx(2*norm.sf(abs(z)))
    assert g["handbook_stat"] == pytest.approx(2*sum(math.log(620/x) for x in times))
    assert g["handbook_df"] == 2*m
    assert g["beta_corrected"] == pytest.approx((m-1)/sum(math.log(620/x) for x in times))


def test_time_terminated_bessel_inversion():
    from rbd.crow_inference import mtbf_factors
    from scipy.special import i1
    for n in (2,22):
        lo, hi = mtbf_factors(n, True, .05)
        for factor,k,target in [(lo,n,.05),(hi,n-1,.95)]:
            x = 2*n/math.sqrt(factor)
            partial = sum((x/2)**(2*j-1)/(math.factorial(j-1)*math.factorial(j)) for j in range(1,k+1))
            assert partial/i1(x) == pytest.approx(target, abs=1e-9)


@pytest.mark.parametrize("method", ["fisher","lr"])
def test_demonstrated_mission_in_graph_and_ram(method):
    raw = graph([4])
    asset = raw["gates"]["G"]["children"][0]
    asset["crow_scenario"] = "rga_frozen"
    result = engine.calc("S",raw,24,method=method)
    row = result.blocks_r[0]
    rate = 22*.61421039993173/620
    assert result.R == pytest.approx(.59269846390792)
    assert engine.summary("S",raw,24).root.R_t == pytest.approx(result.availability)
    assert row.R_t == pytest.approx(result.R)
    no_ttr = graph()
    no_ttr["gates"]["G"]["children"][0]["crow_scenario"] = "rga_frozen"
    assert engine.summary("S",no_ttr,24).root.R_t == pytest.approx(result.R)
    assert all(h == pytest.approx(rate) for _,_,h in row.life_curve)
    assert row.confidence["R"][0] < result.R < row.confidence["R"][1]
    assert row.confidence["crow"]["growth"]["forecast"][-1][1] == pytest.approx(310*rate)
    spec = _build_block_specs(raw)[0]
    assert spec.crow_beta == 1 and spec.crow_lambda == pytest.approx(rate)
    asset["crow_scenario"] = "rga_continued"
    assert engine.calc("S",raw,24).R == pytest.approx(.59497727719449)


def test_critical_table_boundaries_and_legacy_default():
    from rbd.crow_inference import trend_and_fit
    for m in (2,20,100,101):
        fit = trend_and_fit(np.arange(1,m+1),m+1,.8)
        assert not fit["cvm_interpolated"]
        assert bool(fit["cvm_critical"]) == (m <= 100)
    raw = graph()
    raw["gates"]["G"]["children"][0]["ttf"] = [1,2]
    crow = engine.calc("S",raw,1).blocks_r[0].confidence["crow"]
    assert crow["growth"]["cvm_crow"] is None
    assert crow["scenario"] == "operational"
    with pytest.raises(ValueError):
        BlockCreate(name="B",model_type="non_repairable",ttf=TBF,crow_scenario="rga_frozen")


def test_mixed_scenarios_propagate_independently():
    raw = graph()
    children = raw["gates"]["G"]["children"]
    children.append(dict(children[0], name="B", crow_scenario="rga_frozen"))
    result = engine.calc("S", raw, 24)
    assert result.R == pytest.approx(.59497727719449 * .59269846390792)
    assert engine.CrowAMSAA(1., .99).trend == "melhoria"
    assert engine.CrowAMSAA(1., 1.01).trend == "deterioração"
