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
