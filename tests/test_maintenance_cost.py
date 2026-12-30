import math

import pytest

from rbd.maintenance_cost import optimize_replacement_cost
from rbd.models import BlockUpdate
from rbd.report import _maintenance_cost_chart, generate_report_pdf


def test_weibull_age_replacement_has_interior_minimum():
    result = optimize_replacement_cost(
        lambda hours: math.exp(-(hours / 1000) ** 2),
        preventive_cost=100,
        corrective_cost=1000,
        max_interval=5000,
    )
    assert result["optimal_interval"] == pytest.approx(336.45, rel=0.01)
    assert result["minimum_cost_rate"] == pytest.approx(0.6056, rel=0.01)
    assert not result["at_horizon_limit"]
    assert len(result["curve"]) == 101


def test_exponential_has_no_finite_optimum_in_horizon():
    result = optimize_replacement_cost(
        lambda hours: math.exp(-hours / 1000),
        preventive_cost=100,
        corrective_cost=1000,
        max_interval=5000,
    )
    assert result["optimal_interval"] == 5000
    assert result["at_horizon_limit"]


def test_maintenance_cost_validation():
    with pytest.raises(ValueError, match="superar"):
        optimize_replacement_cost(lambda _: 0.9, 1000, 100, 5000)
    with pytest.raises(ValueError, match="positivos"):
        optimize_replacement_cost(lambda _: 0.9, 100, 1000, float("nan"))


def test_block_uses_pmm_as_preventive_cost():
    block = BlockUpdate(custo_pmm=100, corrective_cost=1000)
    assert block.custo_pmm == 100
    assert block.corrective_cost == 1000
    with pytest.raises(ValueError, match="PMM positivo"):
        BlockUpdate(corrective_cost=1000)
    with pytest.raises(ValueError, match="superar"):
        BlockUpdate(custo_pmm=1000, corrective_cost=100)


def test_pdf_renders_maintenance_cost_chart():
    result = optimize_replacement_cost(
        lambda hours: math.exp(-(hours / 1000) ** 2), 100, 1000, 5000
    )
    result.update({"block": "Bomba", "distribution": "Weibull", "model_type": "non_repairable"})
    assert _maintenance_cost_chart(result, 400) is not None
    pdf = generate_report_pdf(
        system_name="Teste",
        t=1000,
        svg_str="<svg width='10' height='10' xmlns='http://www.w3.org/2000/svg'></svg>",
        metrics={"Bomba": {
            "R_t": 0.9, "mttf": 1000, "dist_str": "Weibull",
            "repairable": False, "ib": 1.0, "ci": 0.1, "feasibility": 0.5,
        }},
        R_sys=0.9,
        maintenance_data=[result],
    )
    assert pdf.startswith(b"%PDF")


def test_configured_costs_are_used_for_each_lifetime_block(monkeypatch):
    from rbd.engine import BlockNode, GateNode
    from rbd.maintenance_cost import analyze_configured_maintenance_costs

    class Weibull:
        def R(self, hours):
            return math.exp(-(hours / 1000) ** 2)

    configured = BlockNode("Bomba", [], custo_pmm=100, corrective_cost=1000, dist=Weibull())
    unconfigured = BlockNode("Reserva", [], dist=Weibull())
    root = GateNode("G_ROOT", "series", children=[configured, unconfigured])
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)

    result = analyze_configured_maintenance_costs({}, 5000)
    assert len(result) == 1
    assert result[0]["block"] == "Bomba"
    assert result[0]["optimal_interval"] == pytest.approx(336.45, rel=0.01)


def test_maintenance_cost_endpoint_uses_canvas_interpretation(monkeypatch):
    from fastapi.testclient import TestClient
    from rbd.engine import BlockNode, GateNode
    from rbd.main import app
    seen = {}

    class Weibull:
        def R(self, hours):
            return math.exp(-(hours / 1000) ** 2)

    block = BlockNode("Bomba", [], custo_pmm=100, corrective_cost=1000, dist=Weibull())
    root = GateNode("G_ROOT", "series", children=[block])
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setattr("rbd.main.db.system_exists", lambda system: True)
    monkeypatch.setattr("rbd.main.db.load_graph", lambda system: {"graph": True})
    monkeypatch.setattr("rbd.main._canvas_analysis_raw", lambda system, raw: {"canvas": True})

    def build_tree(raw):
        seen["raw"] = raw
        return root

    monkeypatch.setattr("rbd.engine.build_tree_analytic", build_tree)
    response = TestClient(app).get("/systems/Teste/maintenance-cost", params={
        "block": "Bomba", "max_interval": 5000,
    })
    assert response.status_code == 200
    assert seen["raw"] == {"canvas": True}
    assert response.json()["optimal_interval"] == pytest.approx(336.45, rel=0.01)
