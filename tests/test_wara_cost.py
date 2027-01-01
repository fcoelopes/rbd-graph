"""WARA∞ paper tables (Nguyen et al. 2016) and integration regressions."""
import math

import numpy as np
import pytest

from rbd.wara_cost import StationaryWara, fit_weibull_kijima_ii, optimize_wara_cost


# Tables 1-3, alpha=1 (eta=1), Cp=1. Entries are rounded and
# estimated via Monte Carlo in the article. Compare costs, not the
# very coarsely rounded threshold and interval columns.
PAPER = {
    10: [(17.72,17.69,22.01),(12.30,12.28,15.68),(9.71,9.71,12.74),
         (15.50,15.48,40.70),(7.54,7.54,20.72),(4.92,4.92,13.90),
         (12.51,12.51,46.87),(5.49,5.48,21.39),(3.46,3.46,13.68)],
    100: [(87.46,87.46,220),(60.52,60.50,156),(47.61,47.52,127),
          (34.45,34.41,407),(16.75,16.73,207),(10.91,10.90,139),
          (21.40,21.32,468),(9.33,9.33,213),(5.89,5.89,136)],
    1000: [(408,407,2200),(282,282,1568),(221,221,1274),
           (74.33,74.20,4070),(36.11,36.03,2072),(23.52,23.52,1390),
           (35.64,35.59,4687),(15.58,15.56,2139),(9.85,9.85,1368)],
}


@pytest.mark.parametrize("cf,beta,rho,expected", [
    (cf, beta, rho, costs)
    for cf, rows in PAPER.items()
    for (beta, rho), costs in zip(
        [(b,r) for b in (1.5,3.,4.5) for r in (.2,.5,.8)], rows)
])
def test_paper_costs(cf, beta, rho, expected):
    out = optimize_wara_cost(beta, 1., 1-rho, 1., cf)
    # Reported simulation estimates are rounded and noisy.
    assert out["static_cost_rate"] == pytest.approx(expected[0], rel=.01)
    assert out["failure_limit_cost_rate"] == pytest.approx(expected[1], rel=.01)
    assert out["run_to_failure_rate"] == pytest.approx(expected[2], rel=.01)
    assert out["minimum_cost_rate"] <= out["run_to_failure_rate"]
    assert out["static_interval"] > 0
    assert out["failure_limit_age"] > 0
    assert out["grid_relative_difference"] <= .01


def test_exponential_stationarity_and_no_preventive():
    solver = StationaryWara(1., .6)
    mean, pf = solver.evaluate("run_to_failure")
    assert mean == pytest.approx(1., rel=1e-9)
    assert pf == pytest.approx(1.)
    mean, pf = solver.evaluate("static", .7)
    assert mean == pytest.approx(1-math.exp(-.7))
    assert pf == pytest.approx(mean)
    result = optimize_wara_cost(1., 100., .6, 1., 10.)
    assert result["recommended_strategy"] == "run_to_failure"
    assert result["minimum_cost_rate"] == pytest.approx(.1)


def test_scaling_and_cost_ratio():
    a = optimize_wara_cost(3., 1., .5, 1., 10.)
    b = optimize_wara_cost(3., 1000., .5, 100., 1000.)
    assert b["static_interval"] == pytest.approx(1000*a["static_interval"])
    assert b["minimum_cost_rate"] == pytest.approx(.1*a["minimum_cost_rate"])


def test_conditional_mle_recover_parameters():
    rng = np.random.default_rng(2027)
    beta, eta, q = 2.5, 180., .65
    age = 0.
    tbf = []
    for _ in range(4000):
        dt = eta*((age/eta)**beta+rng.exponential())**(1/beta)-age
        tbf.append(dt)
        age = q*(age+dt)
    fitted = fit_weibull_kijima_ii(tbf, q)
    assert fitted == pytest.approx((beta,eta), rel=.04)
    assert fit_weibull_kijima_ii(tbf, q, 10.) == pytest.approx(fitted, rel=.005)
    assert fit_weibull_kijima_ii([tbf[1],tbf[0],*tbf[2:]], q) != fitted


def test_kijima_cost_not_renewal_and_saved_parameters(monkeypatch):
    from rbd.engine import RepairableBlockNode, GateNode
    from rbd.maintenance_cost import analyze_maintenance_cost
    tbf = [30., 24., 18., 31., 10., 23., 20., 15.]
    node = RepairableBlockNode("Bomba", tbf, [2.,3.],
        repair_policy="imperfect_kijima_ii", repair_effectiveness_q=.5,
        custo_pmm=100., corrective_cost=1000.)
    root = GateNode("G", "series", children=[node])
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)
    out = analyze_maintenance_cost({}, "Bomba")
    beta, eta = fit_weibull_kijima_ii(tbf,.5)
    assert out["method"] == "wara_infinity"
    assert out["weibull_beta"] == pytest.approx(beta)
    assert out["weibull_eta"] == pytest.approx(eta)
    assert out["preventive_cost"] == 100.
    assert out["repair_effectiveness_q"] == .5
    assert out == analyze_maintenance_cost({}, "Bomba", 2.)
    assert "não modifica RGA/RAM" in out["method_note"]


def test_repairable_builder_passes_costs():
    from rbd.engine import build_tree_analytic
    raw = {"root_gate":{"name":"G"}, "gates":{"G":{"type":"series","children":[{
        "kind":"block","name":"Bomba","model_type":"repairable_crow",
        "repairable":True, "ttf":[40.,30.,20.,25.],"repair_times":[2.,3.,2.],
        "repair_policy":"imperfect_kijima_ii","repair_effectiveness_q":.5,
        "custo_pmm":100.,"corrective_cost":1000.,
    }]}}}
    block = build_tree_analytic(raw).children[0]
    assert block.custo_pmm == 100.
    assert block.corrective_cost == 1000.
    assert block.repair_effectiveness_q == .5


def test_unsupported_minimal_repair_is_explicit(monkeypatch):
    from rbd.engine import RepairableBlockNode, GateNode
    from rbd.maintenance_cost import analyze_maintenance_cost
    node = RepairableBlockNode("B", [20.,10.], [2.],
        repair_policy="minimal_repair", repair_effectiveness_q=1.,
        custo_pmm=1., corrective_cost=10.)
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: GateNode("G","series",children=[node]))
    with pytest.raises(ValueError, match="reparo mínimo"):
        analyze_maintenance_cost({}, "B")


def test_pdf_limit_not_misreported_as_run_to_failure():
    from rbd.report import _maintenance_cost_chart, generate_report_pdf
    out = optimize_wara_cost(3., 100., .8, 1., 10.)
    assert out["recommended_strategy"] == "failure_limit"
    assert out["optimal_interval"] is None
    assert out["optimal_virtual_age"] > 0
    out.update(block="Bomba", model_type="repairable_crow", distribution="Weibull")
    assert _maintenance_cost_chart(out, 400) is not None
    pdf = generate_report_pdf(
        system_name="Teste", t=1000,
        svg_str="<svg width='10' height='10' xmlns='http://www.w3.org/2000/svg'></svg>",
        metrics={}, R_sys=.9, maintenance_data=[out],
    )
    assert pdf.startswith(b"%PDF")


def test_wara_cost_endpoint_and_configured_report(monkeypatch):
    from fastapi.testclient import TestClient
    from rbd import main
    from rbd.direct_canvas import compile_canvas
    from rbd.maintenance_cost import analyze_configured_maintenance_costs
    block = dict(name="Bomba", model_type="repairable_crow", repairable=True,
        ttf=[30.,24.,18.,31.,10.,23.,20.,15.], repair_times=[2.,3.,2.],
        repair_policy="imperfect_kijima_ii", repair_effectiveness_q=.5,
        custo_pmm=100., corrective_cost=1000., system="Teste")
    start, end, leaf = "terminal:start", "terminal:end", "block:Bomba"
    canvas = dict(version=4, nodes=[dict(id=n, position=dict(x=x,y=0))
                       for n,x in [(start,0),(leaf,200),(end,400)]],
                  edges=[dict(source=start,target=leaf),dict(source=leaf,target=end)])
    raw = compile_canvas(canvas, [block], [])
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setattr(main, "_load_graph_or_400", lambda s: raw)
    monkeypatch.setattr(main.db, "get_canvas", lambda s: {"version":4})
    response = TestClient(main.app).get("/systems/Teste/maintenance-cost", params={"block":"Bomba"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["method"] == "wara_infinity"
    assert data["repair_effectiveness_q"] == .5
    assert analyze_configured_maintenance_costs(raw) == [data]
    block["repair_policy"], block["repair_effectiveness_q"] = "minimal_repair", 1.
    excluded = analyze_configured_maintenance_costs(compile_canvas(canvas,[block],[]))
    assert "reparo mínimo" in excluded[0]["error"]
