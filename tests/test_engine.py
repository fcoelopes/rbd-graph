"""
tests/test_engine.py — Testes do engine com resultados analíticos verificáveis.

Todos os casos têm solução fechada conhecida — sem tolerâncias arbitrárias.
"""
import math
import pytest

from rbd.engine import (
    BlockNode, GateNode, RepairableBlockNode, FailureModeNode,
    _birnbaum, _birnbaum_avail, _bx_life, _event_space,
    _koon_binomial, _all_identical, _mttf, build_tree, build_tree_ram, calc,
    fit_best, fit_crow_amsaa,
)
from rbd.models import Distribution, CrowAMSAA


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS — constroem nós sem fitting (parâmetros diretos)
# ─────────────────────────────────────────────────────────────────────────────

def make_exp_block(name: str, lambda_: float, **kwargs) -> BlockNode:
    b = BlockNode(name=name, ttf=[], **kwargs)
    b.dist = Distribution("exponential", {"lambda_": lambda_}, aicc=0.0)
    return b


def make_weibull_block(name: str, beta: float, eta: float) -> BlockNode:
    b = BlockNode(name=name, ttf=[])
    b.dist = Distribution("weibull", {"beta": beta, "eta": eta}, aicc=0.0)
    return b


def make_gate(gate_type: str, children: list, k: int = 1) -> GateNode:
    g = GateNode(name="G", gate_type=gate_type, k=k)
    g.children = children
    return g


def test_optimize_high_target_returns_only_constraint_satisfying_solution(monkeypatch):
    """Regressão: objetivo exponencial não pode devolver solução inválida como ótima."""
    from rbd import engine

    blocks = [
        make_exp_block("B1", 0.0057, feasibility=0.5, r_max=1.0),
        make_exp_block("B2", 0.00075, feasibility=0.5, r_max=1.0),
        make_exp_block("B3", 0.00157, feasibility=0.5, r_max=1.0),
    ]
    root = make_gate("series", blocks)
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: root)

    result = engine.optimize_allocation("S", {}, t=150.0, R_target=0.98)

    assert result.feasible
    assert result.R_achieved >= 0.98
    assert result.R_achieved == pytest.approx(math.prod(b.R_target for b in result.blocks), abs=1e-12)
    assert math.isfinite(result.total_cost)
    assert result.total_cost == pytest.approx(sum(block.cost for block in result.blocks))
    # Independent first-order optimality for a series system with interior
    # components: C_i'(R_i) * R_i must be equal across all components.
    multipliers = [b.cost * 0.5 * (1 - b.R_current) * b.R_target / (1 - b.R_target) ** 2
                   for b in result.blocks]
    assert max(multipliers) == pytest.approx(min(multipliers), rel=1e-4)


@pytest.mark.parametrize("gate_type,baseline,target,expected,k", [
    ("series", 0.8, 0.95, 0.95 ** (1/3), 1),
    ("parallel", 0.55, 0.98, 1 - math.sqrt(0.02), 1),
    ("koon", 0.7, 0.95, 0.8646496378284162, 2),
])
def test_optimize_symmetric_topologies(monkeypatch, gate_type, baseline, target, expected, k):
    from rbd import engine

    n = 2 if gate_type == "parallel" else 3
    blocks = [make_exp_block(f"B{i}", -math.log(baseline), feasibility=0.5) for i in range(n)]
    root = make_gate(gate_type, blocks, k=k)
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: root)
    result = engine.optimize_allocation("S", {}, t=1.0, R_target=target)

    assert result.feasible and result.R_achieved >= target
    assert [b.R_target for b in result.blocks] == pytest.approx([expected] * n, abs=1e-7)
    rs = [b.R_target for b in result.blocks]
    actual = (math.prod(rs) if gate_type == "series" else
              1 - math.prod(1 - r for r in rs) if gate_type == "parallel" else
              rs[0]*rs[1] + rs[0]*rs[2] + rs[1]*rs[2] - 2*math.prod(rs))
    assert result.R_achieved == pytest.approx(actual, abs=1e-12)


def test_optimize_already_met_keeps_current_reliabilities_without_cost(monkeypatch):
    from rbd import engine

    blocks = [make_exp_block(f"B{i}", -math.log(r)) for i, r in enumerate([0.9, 0.95])]
    root = make_gate("series", blocks)
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: root)
    monkeypatch.setattr(engine, "minimize", lambda *args, **kwargs: pytest.fail("Meta já atendida"))
    result = engine.optimize_allocation("S", {}, t=1.0, R_target=0.8)
    assert result.feasible and result.total_cost == 0
    assert result.R_achieved == pytest.approx(0.855)
    assert all(b.delta_R == b.cost == 0 for b in result.blocks)


def test_optimize_rejects_target_above_configured_max_even_within_old_tolerance(monkeypatch):
    from rbd import engine

    root = make_gate("series", [make_exp_block("B", -math.log(0.8), r_max=0.9)])
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: root)
    with pytest.raises(ValueError, match="não atingível"):
        engine.optimize_allocation("S", {}, t=1.0, R_target=0.8999995)


def test_optimize_no_margin_never_marks_unmet_target_feasible(monkeypatch):
    from rbd import engine

    root = make_gate("series", [make_exp_block("B", -math.log(0.8), r_max=0.8)])
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: root)
    result = engine.optimize_allocation("S", {}, t=1.0, R_target=0.80001)
    assert not result.feasible
    assert result.R_achieved == pytest.approx(0.8)


def test_optimize_rejects_infeasible_solver_results(monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    from rbd import engine

    root = make_gate("series", [make_exp_block("B", -math.log(0.8))])
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: root)
    monkeypatch.setattr(engine, "minimize", lambda *args, **kwargs: SimpleNamespace(
        success=True, x=np.array([0.949]), message="simulated infeasible result"))
    with pytest.raises(RuntimeError, match="não convergiu"):
        engine.optimize_allocation("S", {}, t=1.0, R_target=0.95)



# ─────────────────────────────────────────────────────────────────────────────
# 1. DISTRIBUIÇÃO — R(t) analítico
# ─────────────────────────────────────────────────────────────────────────────

class TestDistribution:

    def test_exponential_R(self):
        """R(t) = e^{-λt}"""
        d = Distribution("exponential", {"lambda_": 0.001}, aicc=0.0)
        assert abs(d.R(1000) - math.exp(-1.0)) < 1e-10

    def test_weibull_R(self):
        """R(t) = e^{-(t/η)^β}"""
        d = Distribution("weibull", {"beta": 2.0, "eta": 1000.0}, aicc=0.0)
        t = 500.0
        expected = math.exp(-((t / 1000.0) ** 2.0))
        assert abs(d.R(t) - expected) < 1e-10

    def test_R_at_zero_is_one(self):
        d = Distribution("exponential", {"lambda_": 0.001}, aicc=0.0)
        assert d.R(0) == 1.0

    def test_R_decreasing(self):
        """R(t) deve ser monotonicamente decrescente."""
        d = Distribution("weibull", {"beta": 2.5, "eta": 5000.0}, aicc=0.0)
        ts = [0, 100, 500, 1000, 5000, 10000]
        rs = [d.R(t) for t in ts]
        assert all(rs[i] >= rs[i+1] for i in range(len(rs)-1))

    def test_reliasoft_life_data_example_uses_mle_weibull_fit(self):
        ttf = [2145, 3031, 3373, 3847, 4347, 4624, 5381, 5568, 6591, 7171, 7765, 8893]
        dist, _, _ = fit_best(ttf)

        assert dist.dist_type == "weibull"
        assert dist.params["beta"] == pytest.approx(2.9169, abs=0.0001)
        assert dist.params["eta"] == pytest.approx(5878.84, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# 2. SÉRIE — produto das confiabilidades
# ─────────────────────────────────────────────────────────────────────────────

class TestSeries:

    def test_two_exponential_series(self):
        """
        R_sys = e^{-λ1·t} × e^{-λ2·t} = e^{-(λ1+λ2)·t}
        """
        λ1, λ2, t = 0.001, 0.002, 500.0
        b1 = make_exp_block("B1", λ1)
        b2 = make_exp_block("B2", λ2)
        gate = make_gate("series", [b1, b2])

        expected = math.exp(-(λ1 + λ2) * t)
        assert abs(gate.R(t) - expected) < 1e-10

    def test_three_exponential_series(self):
        λs = [0.001, 0.0005, 0.002]
        t  = 200.0
        blocks = [make_exp_block(f"B{i}", l) for i, l in enumerate(λs)]
        gate   = make_gate("series", blocks)

        expected = math.exp(-sum(λs) * t)
        assert abs(gate.R(t) - expected) < 1e-10

    def test_series_lower_than_weakest(self):
        """R_sys em série < R do componente mais fraco."""
        b1 = make_exp_block("B1", 0.001)
        b2 = make_exp_block("B2", 0.01)
        gate = make_gate("series", [b1, b2])
        t = 100.0
        assert gate.R(t) < min(b1.R(t), b2.R(t))


# ─────────────────────────────────────────────────────────────────────────────
# 3. PARALELO — 1 - ∏(1 - Ri)
# ─────────────────────────────────────────────────────────────────────────────

class TestParallel:

    def test_two_exponential_parallel(self):
        """
        R_sys = 1 - (1 - e^{-λ1·t})(1 - e^{-λ2·t})
        """
        λ1, λ2, t = 0.001, 0.002, 500.0
        b1 = make_exp_block("B1", λ1)
        b2 = make_exp_block("B2", λ2)
        gate = make_gate("parallel", [b1, b2])

        r1 = math.exp(-λ1 * t)
        r2 = math.exp(-λ2 * t)
        expected = 1.0 - (1.0 - r1) * (1.0 - r2)
        assert abs(gate.R(t) - expected) < 1e-10

    def test_parallel_higher_than_best(self):
        """R_sys em paralelo > R do componente mais confiável."""
        b1 = make_exp_block("B1", 0.001)
        b2 = make_exp_block("B2", 0.01)
        gate = make_gate("parallel", [b1, b2])
        t = 100.0
        assert gate.R(t) > max(b1.R(t), b2.R(t))

    def test_parallel_identical_components(self):
        """
        R_sys = 1 - (1-R)^n para componentes idênticos.
        """
        λ, t, n = 0.001, 500.0, 3
        R_comp = math.exp(-λ * t)
        expected = 1.0 - (1.0 - R_comp) ** n
        blocks = [make_exp_block(f"B{i}", λ) for i in range(n)]
        gate   = make_gate("parallel", blocks)
        assert abs(gate.R(t) - expected) < 1e-10

    def test_composed_pump_systems_as_parallel_equipment(self):
        """
        Um equipamento maior pode usar subsistemas já expandidos como gates filhos.
        Exemplo: Bomba A 1oo1 + Bomba B 1oo1 em paralelo no pacote.
        """
        raw = {
            "root_gate": {"name": "Pacote/G_PAR", "type": "parallel", "k": 1},
            "gates": {
                "Pacote/G_PAR": {
                    "name": "Pacote/G_PAR",
                    "type": "parallel",
                    "k": 1,
                    "children": [
                        {"kind": "gate", "name": "Bomba A/G_ROOT"},
                        {"kind": "gate", "name": "Bomba B/G_ROOT"},
                    ],
                },
                "Bomba A/G_ROOT": {
                    "name": "Bomba A/G_ROOT",
                    "type": "series",
                    "k": 1,
                    "children": [
                        {"kind": "block", "name": "Bomba A/Motor", "ttf": [100, 200, 300, 400]},
                    ],
                },
                "Bomba B/G_ROOT": {
                    "name": "Bomba B/G_ROOT",
                    "type": "series",
                    "k": 1,
                    "children": [
                        {"kind": "block", "name": "Bomba B/Motor", "ttf": [120, 220, 320, 420]},
                    ],
                },
            },
        }

        root = build_tree(raw)
        t = 100.0
        r_a = root.children[0].R(t)
        r_b = root.children[1].R(t)
        expected = 1.0 - (1.0 - r_a) * (1.0 - r_b)

        assert root.R(t) == pytest.approx(expected)


# ─────────────────────────────────────────────────────────────────────────────
# 4. k-OUT-OF-n — binomial vs Event Space
# ─────────────────────────────────────────────────────────────────────────────

class TestKoon:

    def test_koon_binomial_2of3(self):
        """
        R_sys(2/3) = C(3,2)R²(1-R) + C(3,3)R³
                   = 3R²(1-R) + R³
        """
        R = 0.90
        expected = 3 * R**2 * (1-R) + R**3
        assert abs(_koon_binomial(R, 2, 3) - expected) < 1e-10

    def test_koon_binomial_equals_event_space_identical(self):
        """Para componentes idênticos, binomial == Event Space."""
        R, k, n = 0.85, 2, 4
        rs = [R] * n
        assert abs(_koon_binomial(R, k, n) - _event_space(rs, k)) < 1e-9

    def test_koon_1ofn_equals_parallel(self):
        """1-out-of-n é equivalente a paralelo simples."""
        rs = [0.90, 0.85, 0.92]
        r_koon    = _event_space(rs, k=1)
        r_parallel = 1.0 - (1-0.90) * (1-0.85) * (1-0.92)
        assert abs(r_koon - r_parallel) < 1e-10

    def test_koon_nofn_equals_series(self):
        """n-out-of-n é equivalente a série."""
        rs = [0.90, 0.85, 0.92]
        r_koon   = _event_space(rs, k=3)
        r_series = 0.90 * 0.85 * 0.92
        assert abs(r_koon - r_series) < 1e-10

    def test_all_identical_detection(self):
        assert _all_identical([0.9, 0.9, 0.9]) is True
        assert _all_identical([0.9, 0.85, 0.9]) is False

    def test_koon_2of4_numerical(self):
        """Caso numérico do slide 19: 4 bombas R=0.90, 2/4."""
        R = 0.90
        expected = (
            math.comb(4,2) * R**2 * (1-R)**2 +
            math.comb(4,3) * R**3 * (1-R)**1 +
            math.comb(4,4) * R**4 * (1-R)**0
        )  # = 0.9963
        assert abs(_koon_binomial(R, 2, 4) - expected) < 1e-10
        assert abs(expected - 0.9963) < 1e-4

    def test_koon_non_identical_matches_bruteforce(self):
        """Poisson-binomial deve bater com enumeração exata em n pequeno."""
        rs = [0.91, 0.73, 0.82, 0.66, 0.95]
        k = 3
        expected = 0.0
        # Enumeração exponencial apenas para este caso pequeno (n <= 10).
        for mask in range(1 << len(rs)):
            if bin(mask).count("1") >= k:
                p = 1.0
                for i, r in enumerate(rs):
                    p *= r if (mask >> i) & 1 else (1.0 - r)
                expected += p

        assert abs(_event_space(rs, k) - expected) < 1e-12

    def test_koon_non_identical_large_is_finite(self):
        """Caso grande não idêntico deve usar DP, sem enumerar 2^n estados."""
        rs = [0.50 + i * 0.01 for i in range(40)]
        value = _event_space(rs, k=30)
        assert 0.0 <= value <= 1.0
        assert math.isfinite(value)


# ─────────────────────────────────────────────────────────────────────────────
# 5. MTTF — integral analítica
# ─────────────────────────────────────────────────────────────────────────────

class TestMTTF:

    def test_exponential_mttf(self):
        """MTTF(Exponencial) = 1/λ"""
        λ = 0.001
        R_func = lambda t: math.exp(-λ * t)
        mttf   = _mttf(R_func)
        assert abs(mttf - 1.0/λ) / (1.0/λ) < 0.001  # erro < 0.1%

    def test_weibull_mttf(self):
        """MTTF(Weibull) = η × Γ(1 + 1/β)"""
        beta, eta = 2.0, 1000.0
        R_func = lambda t: math.exp(-((t/eta)**beta)) if t > 0 else 1.0
        mttf   = _mttf(R_func)
        expected = eta * math.gamma(1 + 1/beta)
        assert abs(mttf - expected) / expected < 0.005  # erro < 0.5%


# ─────────────────────────────────────────────────────────────────────────────
# 6. Bx LIFE
# ─────────────────────────────────────────────────────────────────────────────

class TestBxLife:

    def test_b10_exponential(self):
        """B10: R(t) = 0.90 → t = -ln(0.90)/λ"""
        λ = 0.001
        R_func  = lambda t: math.exp(-λ * t)
        b10     = _bx_life(R_func, 10.0)
        expected = -math.log(0.90) / λ
        assert abs(b10 - expected) / expected < 0.001

    def test_b50_exponential(self):
        """B50 (mediana): t = ln(2)/λ"""
        λ = 0.001
        R_func  = lambda t: math.exp(-λ * t)
        b50     = _bx_life(R_func, 50.0)
        expected = math.log(2) / λ
        assert abs(b50 - expected) / expected < 0.001


# ─────────────────────────────────────────────────────────────────────────────
# 7. IMPORTÂNCIA DE BIRNBAUM
# ─────────────────────────────────────────────────────────────────────────────

class TestBirnbaum:

    def test_series_birnbaum_formula(self):
        """
        Em série: IB_i = ∏_{j≠i} R_j
        """
        λs = [0.001, 0.002, 0.0015]
        t  = 200.0
        blocks = [make_exp_block(f"B{i}", l) for i, l in enumerate(λs)]
        gate   = make_gate("series", blocks)

        for i, b in enumerate(blocks):
            ib = _birnbaum(gate, b, t)
            expected = math.prod(
                math.exp(-λs[j] * t) for j in range(len(λs)) if j != i
            )
            assert abs(ib - expected) < 1e-4

    def test_birnbaum_override_reset_on_exception(self):
        """
        Garante que _override_r é sempre resetado mesmo se root.R() lançar.
        """
        b = make_exp_block("B", 0.001)
        gate = make_gate("series", [b])

        # Injeta falha temporária em R()
        original_combine = gate._combine
        gate._combine = lambda values: (_ for _ in ()).throw(RuntimeError("falha injetada"))

        with pytest.raises(RuntimeError):
            _birnbaum(gate, b, 100.0)

        # _override_r deve estar None após a exceção
        assert b._override_r is None

        # Restaura e verifica que R() funciona normalmente
        gate._combine = original_combine
        assert gate.R(100.0) > 0


# ─────────────────────────────────────────────────────────────────────────────
# 8. CROW-AMSAA
# ─────────────────────────────────────────────────────────────────────────────

class TestCrowAMSAA:

    def test_homogeneous_poisson_beta_one(self):
        """
        Para um HPP (β=1), o MLE do Crow-AMSAA deve retornar β≈1.
        TTFs de Exponencial são consistentes com HPP.
        """
        import random
        random.seed(42)
        λ = 0.01
        tbf = [random.expovariate(λ) for _ in range(50)]
        model = fit_crow_amsaa(tbf)
        assert abs(model.beta - 1.0) < 0.2  # tolerância razoável para n=50

    def test_intensity_increases_with_beta_gt_1(self):
        """Com β>1, intensidade deve crescer com o tempo."""
        model = CrowAMSAA(lambda_=1e-4, beta=2.0)
        assert model.intensity(100) < model.intensity(500) < model.intensity(1000)

    def test_intensity_decreases_with_beta_lt_1(self):
        """Com β<1, intensidade deve decrescer com o tempo."""
        model = CrowAMSAA(lambda_=1e-4, beta=0.5)
        assert model.intensity(100) > model.intensity(500) > model.intensity(1000)

    def test_trend_labels(self):
        assert CrowAMSAA(lambda_=1e-4, beta=0.8).trend  == "melhoria"
        assert CrowAMSAA(lambda_=1e-4, beta=1.0).trend  == "estável"
        assert CrowAMSAA(lambda_=1e-4, beta=1.5).trend  == "deterioração"


# ─────────────────────────────────────────────────────────────────────────────
# 10. EXEMPLOS DAS AULAS — R_sys a partir de R dos blocos
# ─────────────────────────────────────────────────────────────────────────────

class TestExemplosAulas:
    """
    Casos retirados diretamente dos slides do curso de Consultor de
    Confiabilidade. Passamos R conhecido de cada componente e verificamos
    o R_sys calculado — exatamente como o engenheiro faz na prática.
    """

    def _gate_with_R(self, gate_type: str, reliabilities: list[float],
                     k: int = 1) -> GateNode:
        """Cria gate com blocos de R fixo (sem fitting)."""
        blocks = []
        for i, R in enumerate(reliabilities):
            b = BlockNode(name=f"B{i+1}", ttf=[])
            b._override_r = R
            blocks.append(b)
        gate = GateNode(name="G", gate_type=gate_type, k=k)
        gate.children = blocks
        return gate

    # ── Aula 2, slide 8 — Série: Moto Gerador ────────────────────────────────
    def test_serie_moto_gerador(self):
        """
        Motor=99.7%, Acoplamento=97.5%, Gerador=99.9%
        R_sys = 0.997 × 0.975 × 0.999 = 97.11%
        """
        gate = self._gate_with_R("series", [0.997, 0.975, 0.999])
        expected = 0.997 * 0.975 * 0.999
        assert abs(gate.R(1.0) - expected) < 1e-6

    # ── Aula 2, slide 10 — Série: impacto do número de itens ─────────────────
    def test_serie_10_itens_095(self):
        """
        10 itens em série, cada R=95%
        R_sys = 0.95^10 = 59.87%
        """
        gate = self._gate_with_R("series", [0.95] * 10)
        expected = 0.95 ** 10
        assert abs(gate.R(1.0) - expected) < 1e-6

    # ── Aula 2, slide 13 — Paralelo: Ar Comprimido ───────────────────────────
    def test_paralelo_ar_comprimido(self):
        """
        C1=99.7%, C2=97.5%, C3=99.9%
        R_sys = 1 - (1-0.997)(1-0.975)(1-0.999) = 99.9999993%
        """
        gate = self._gate_with_R("parallel", [0.997, 0.975, 0.999])
        expected = 1 - (1-0.997) * (1-0.975) * (1-0.999)
        assert abs(gate.R(1.0) - expected) < 1e-9

    # ── Aula 2, slide 15 — Paralelo: impacto do número de itens ─────────────
    def test_paralelo_10_itens_095(self):
        """
        10 itens em paralelo, cada R=95%
        R_sys = 1 - 0.05^10 ≈ 99.9999999999%
        """
        gate = self._gate_with_R("parallel", [0.95] * 10)
        expected = 1 - (0.05 ** 10)
        assert abs(gate.R(1.0) - expected) < 1e-12

    # ── Aula 2, slide 19 — k/n: 4 bombas 2 bons em 4 ────────────────────────
    def test_koon_bombas_2de4(self):
        """
        4 bombas idênticas R=90%, configuração 2 bons em 4.
        R_sys = C(4,2)×0.9²×0.1² + C(4,3)×0.9³×0.1 + C(4,4)×0.9⁴ = 99.63%
        """
        gate = self._gate_with_R("koon", [0.90] * 4, k=2)
        expected = (
            math.comb(4, 2) * 0.90**2 * 0.10**2 +
            math.comb(4, 3) * 0.90**3 * 0.10**1 +
            math.comb(4, 4) * 0.90**4 * 0.10**0
        )  # = 0.9963
        assert abs(gate.R(1.0) - expected) < 1e-6
        assert abs(expected - 0.9963) < 1e-4

    # ── Aula 2, slide 20 — k/n: impacto do k (10 itens R=95%) ───────────────
    def test_koon_impacto_k(self):
        """
        10 itens R=95%, k=1 até k=10.
        k=1  → equivale a paralelo  → R ≈ 99.9999999%
        k=10 → equivale a série     → R = 0.95^10 ≈ 59.87%
        """
        rs = [0.95] * 10
        R_k1  = _event_space(rs, k=1)
        R_k10 = _event_space(rs, k=10)

        # k=1: deve ser próximo de paralelo puro
        expected_parallel = 1 - (0.05 ** 10)
        assert abs(R_k1 - expected_parallel) < 1e-9

        # k=10: deve ser igual a série pura
        expected_series = 0.95 ** 10
        assert abs(R_k10 - expected_series) < 1e-6

        # Monotônico: R diminui conforme k aumenta
        Rs = [_event_space(rs, k=k) for k in range(1, 11)]
        assert all(Rs[i] >= Rs[i+1] for i in range(len(Rs)-1))

    # ── Aula 2, slide 16 — Configuração mista ────────────────────────────────
    def test_misto_serie_com_paralelo(self):
        """
        Sistema A → (B∥C) → série
        Topologia: A em série com subsistema paralelo (B, C)
        R_sys = R_A × [1 - (1-R_B)(1-R_C)]
        """
        R_A, R_B, R_C = 0.95, 0.90, 0.90

        g_par = GateNode(name="G_PAR", gate_type="parallel")
        b_b = BlockNode(name="B", ttf=[])
        b_b.dist = Distribution("exponential", {"lambda_": -math.log(R_B)}, aicc=0.0)
        b_c = BlockNode(name="C", ttf=[])
        b_c.dist = Distribution("exponential", {"lambda_": -math.log(R_C)}, aicc=0.0)
        g_par.children = [b_b, b_c]

        b_a = BlockNode(name="A", ttf=[])
        b_a.dist = Distribution("exponential", {"lambda_": -math.log(R_A)}, aicc=0.0)

        g_serie = GateNode(name="G_SERIE", gate_type="series")
        g_serie.children = [b_a, g_par]

        R_par = 1 - (1 - R_B) * (1 - R_C)
        expected = R_A * R_par
        assert abs(g_serie.R(1.0) - expected) < 1e-9

# ─────────────────────────────────────────────────────────────────────────────

class TestMixedSystem:

    def _make_raw(self, children_serie, children_paralelo):
        """Helper: (serie1, serie2) em série com paralelo(par1, par2)."""
        return {
            "root_gate": {"name": "G_SERIE", "type": "series", "k": 1},
            "gates": {
                "G_SERIE": {
                    "name": "G_SERIE", "type": "series", "k": 1,
                    "children": children_serie + [{"kind": "gate", "name": "G_PAR"}],
                },
                "G_PAR": {
                    "name": "G_PAR", "type": "parallel", "k": 1,
                    "children": children_paralelo,
                },
            },
        }

    def test_mixed_series_parallel_analytical(self):
        """
        Sistema: B1 -série- (B2 ∥ B3)
        R_sys = R1 × [1 - (1-R2)(1-R3)]
        """
        λ1, λ2, λ3, t = 0.001, 0.002, 0.002, 300.0
        R1 = math.exp(-λ1 * t)
        R2 = math.exp(-λ2 * t)
        R3 = math.exp(-λ3 * t)
        expected = R1 * (1 - (1-R2) * (1-R3))

        raw = self._make_raw(
            children_serie=[{
                "kind": "block", "name": "B1",
                "ttf": [1000, 900, 1100, 950, 1050],
                "repairable": False, "repair_times": [],
                "feasibility": 0.5, "r_max": 1.0,
            }],
            children_paralelo=[
                {"kind": "block", "name": "B2",
                 "ttf": [500, 450, 550, 480, 520],
                 "repairable": False, "repair_times": [],
                 "feasibility": 0.5, "r_max": 1.0},
                {"kind": "block", "name": "B3",
                 "ttf": [500, 450, 550, 480, 520],
                 "repairable": False, "repair_times": [],
                 "feasibility": 0.5, "r_max": 1.0},
            ],
        )

        root = build_tree(raw)
        # Ajusta os parâmetros diretamente para usar valores exatos
        blocks = []
        from rbd.engine import _collect_nodes
        _collect_nodes(root, blocks, [])
        for b in blocks:
            λ = {"B1": λ1, "B2": λ2, "B3": λ3}[b.name]
            b.dist = Distribution("exponential", {"lambda_": λ}, aicc=0.0)

        assert abs(root.R(t) - expected) < 1e-10

    def test_analytical_builder_accepts_repairable_nonrepairable_mix(self):
        """Gate misto expõe confiabilidade de missão e disponibilidade estrutural."""
        raw = {
            "root_gate": {"name": "G", "type": "series", "k": 1},
            "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "A",
                 "ttf": [100, 140, 180, 220, 260], "repairable": False, "repair_times": [],
                 "feasibility": 0.5, "r_max": 1.0},
                {"kind": "block", "name": "B",
                 "ttf": [100, 140, 180, 220, 260], "repairable": True,
                 "repair_times": [10, 12, 11, 13], "feasibility": 0.5, "r_max": 1.0},
            ]}},
        }
        root = build_tree(raw)
        all_nr, all_r = [], []
        from rbd.engine import _collect_nodes
        _collect_nodes(root, all_nr, all_r)

        assert [b.name for b in all_nr] == ["A"]
        assert [b.name for b in all_r] == ["B"]
        assert 0.0 < root.R(100.0) < 1.0
        assert 0.0 < root.A(100.0) < 1.0

        result = calc("Mixed", raw, t=100.0)
        assert [b.name for b in result.blocks_nr] == ["A"]
        assert [b.name for b in result.blocks_r] == ["B"]
        assert result.R is not None
        assert result.availability is not None
        assert result.metrics.metric_type == "availability"

    def test_ram_builder_allows_repairable_nonrepairable_mix(self):
        """Builder RAM aceita topologia mista para simulação por estados."""
        raw = {
            "root_gate": {"name": "G", "type": "series", "k": 1},
            "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "A",
                 "ttf": [100, 140, 180, 220, 260], "repairable": False, "repair_times": [],
                 "feasibility": 0.5, "r_max": 1.0},
                {"kind": "block", "name": "B",
                 "ttf": [100, 140, 180, 220, 260], "repairable": True,
                 "repair_times": [10, 12, 11, 13], "feasibility": 0.5, "r_max": 1.0},
            ]}},
        }

        root = build_tree_ram(raw)
        all_nr, all_r = [], []
        from rbd.engine import _collect_nodes
        _collect_nodes(root, all_nr, all_r)

        assert [b.name for b in all_nr] == ["A"]
        assert [b.name for b in all_r] == ["B"]

    def test_builder_uses_model_type_for_homogeneity(self):
        """model_type explícito prevalece sobre flags legadas na classificação."""
        raw = {
            "root_gate": {"name": "G", "type": "series", "k": 1},
            "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "A",
                 "model_type": "replaceable", "repairable": False,
                 "ttf": [100, 140, 180, 220, 260], "repair_times": [1, 1, 1],
                 "feasibility": 0.5, "r_max": 1.0},
                {"kind": "block", "name": "B",
                 "model_type": "repairable_crow", "repairable": False,
                 "ttf": [100, 140, 180, 220, 260], "repair_times": [10, 12, 11, 13],
                 "feasibility": 0.5, "r_max": 1.0},
            ]}},
        }

        analytic_root = build_tree(raw)
        analytic_nr, analytic_r = [], []
        from rbd.engine import _collect_nodes
        _collect_nodes(analytic_root, analytic_nr, analytic_r)
        assert [(b.name, b.model_type) for b in analytic_nr] == [("A", "replaceable")]
        assert [(b.name, b.model_type) for b in analytic_r] == [("B", "repairable_crow")]

        root = build_tree_ram(raw)
        all_nr, all_r = [], []
        _collect_nodes(root, all_nr, all_r)

        assert [(b.name, b.model_type) for b in all_nr] == [("A", "replaceable")]
        assert [(b.name, b.model_type) for b in all_r] == [("B", "repairable_crow")]


# ─────────────────────────────────────────────────────────────────────────────
# 11. CONTRATO DE PROCESSOS PERSISTIDOS
# ─────────────────────────────────────────────────────────────────────────────

class TestPersistedProcesses:

    def _raw_replaceable_fixed_mttr(self):
        return {
            "root_gate": {"name": "G", "type": "series", "k": 1},
            "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "A",
                 "model_type": "replaceable",
                 "failure_process": "fitted_lifetime",
                 "repair_process": "fixed_mttr",
                 "repairable": False,
                 "ttf": [100, 140, 180, 220, 260],
                 "repair_times": [2],
                 "feasibility": 0.5, "r_max": 1.0},
            ]}},
        }

    def test_build_tree_keeps_persisted_processes_on_block_node(self):
        root = build_tree(self._raw_replaceable_fixed_mttr())
        block = root.children[0]

        assert block.model_type == "replaceable"
        assert block.failure_process == "fitted_lifetime"
        assert block.repair_process == "fixed_mttr"

    def test_calc_returns_persisted_processes(self):
        result = calc("S1", self._raw_replaceable_fixed_mttr(), t=50)

        assert result.blocks_nr[0].failure_process == "fitted_lifetime"
        assert result.blocks_nr[0].repair_process == "fixed_mttr"

    def test_summary_returns_persisted_processes(self):
        from rbd.engine import summary

        result = summary("S1", self._raw_replaceable_fixed_mttr(), t=50)

        assert result.root.blocks[0].failure_process == "fitted_lifetime"
        assert result.root.blocks[0].repair_process == "fixed_mttr"

    def test_summary_accepts_repairable_crow_system(self):
        from rbd.engine import summary

        raw = {
            "root_gate": {"name": "G", "type": "series", "k": 1},
            "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "Bomba",
                 "model_type": "repairable_crow",
                 "failure_process": "crow_amsaa",
                 "repair_process": "fitted_ttr",
                 "repairable": True,
                 "ttf": [5200, 4800, 4400, 4100, 3800, 3500],
                 "repair_times": [8, 12, 10, 6, 14, 9],
                 "feasibility": 0.5, "r_max": 1.0},
                {"kind": "block", "name": "Motor",
                 "model_type": "repairable_crow",
                 "failure_process": "crow_amsaa",
                 "repair_process": "fitted_ttr",
                 "repairable": True,
                 "ttf": [7200, 7800, 8400, 8900, 9500, 10200],
                 "repair_times": [18, 24, 20, 16, 28, 22],
                 "feasibility": 0.5, "r_max": 1.0},
            ]}},
        }

        result = summary("S1", raw, t=3860)

        assert result.R_sistema > 0
        assert result.root.R_t == result.R_sistema
        assert [b.name for b in result.root.blocks] == ["Bomba", "Motor"]
        assert all(b.model_type == "repairable_crow" for b in result.root.blocks)
        assert all(0 < b.R_t <= 1 for b in result.root.blocks)

    def test_build_tree_accepts_repairable_failure_modes(self):
        raw = {
            "root_gate": {"name": "G", "type": "series", "k": 1},
            "gates": {"G": {"name": "G", "type": "series", "k": 1, "children": [
                {"kind": "block", "name": "Compressor",
                 "model_type": "repairable_failure_modes",
                 "failure_process": "competing_modes",
                 "repair_process": "fixed_mttr",
                 "repairable": False,
                 "ttf": [],
                 "repair_times": [4],
                 "feasibility": 0.5, "r_max": 1.0,
                 "failure_modes": [
                     {"name": "Selo", "ttf": [100, 120, 140], "suspended": []},
                     {"name": "Mancal", "ttf": [200, 220, 240], "suspended": []},
                 ]},
            ]}},
        }

        root = build_tree(raw)
        block = root.children[0]

        assert block.model_type == "repairable_failure_modes"
        assert block.failure_process == "competing_modes"
        assert block.repair_process == "fixed_mttr"
        assert len(block.failure_modes) == 2


# ─────────────────────────────────────────────────────────────────────────────
# 12. MODOS DE FALHA — riscos competitivos
# ─────────────────────────────────────────────────────────────────────────────

class TestFailureModes:
    """
    Modos de falha independentes num mesmo bloco seguem o modelo de
    riscos competitivos: R_bloco = ∏ R_modo_i  (série interna).
    """

    def _make_mode(self, name: str, lambda_: float) -> FailureModeNode:
        fm = FailureModeNode(name=name, ttf=[])
        fm.dist = Distribution("exponential", {"lambda_": lambda_}, aicc=0.0)
        return fm

    def test_competing_risks_two_modes(self):
        """
        Dois modos Exponenciais: R_bloco = e^{-λ1t} × e^{-λ2t} = e^{-(λ1+λ2)t}
        """
        λ1, λ2, t = 0.001, 0.002, 200.0
        fm1 = self._make_mode("Fadiga",   λ1)
        fm2 = self._make_mode("Desgaste", λ2)
        b = BlockNode(name="Rolamento", ttf=[], failure_modes=[fm1, fm2])
        b.dist = fm1.dist

        expected = math.exp(-(λ1 + λ2) * t)
        assert abs(b.R(t) - expected) < 1e-10

    def test_competing_risks_three_modes(self):
        """Três modos: R_bloco = e^{-(λ1+λ2+λ3)t}"""
        λs = [0.001, 0.002, 0.0015]
        t  = 300.0
        fms = [self._make_mode(f"M{i}", l) for i, l in enumerate(λs)]
        b   = BlockNode(name="B", ttf=[], failure_modes=fms)
        b.dist = fms[0].dist

        expected = math.exp(-sum(λs) * t)
        assert abs(b.R(t) - expected) < 1e-10

    def test_block_without_modes_unchanged(self):
        """Bloco sem modos de falha: comportamento original preservado."""
        λ, t = 0.001, 500.0
        b = BlockNode(name="B", ttf=[])
        b.dist = Distribution("exponential", {"lambda_": λ}, aicc=0.0)

        expected = math.exp(-λ * t)
        assert abs(b.R(t) - expected) < 1e-10
        assert b.failure_modes == []

    def test_competing_risks_lower_than_each_mode(self):
        """R_bloco com modos < R de cada modo individual."""
        λ1, λ2, t = 0.001, 0.002, 200.0
        fm1 = self._make_mode("M1", λ1)
        fm2 = self._make_mode("M2", λ2)
        b   = BlockNode(name="B", ttf=[], failure_modes=[fm1, fm2])
        b.dist = fm1.dist

        assert b.R(t) < fm1.R(t)
        assert b.R(t) < fm2.R(t)

    def test_competing_risks_in_series_system(self):
        """
        Sistema série com bloco que tem modos de falha.
        R_sys = R_bloco_com_modos × R_bloco_simples
              = e^{-(λ1+λ2)t} × e^{-λ3t}
        """
        λ1, λ2, λ3, t = 0.001, 0.002, 0.0005, 200.0

        fm1 = self._make_mode("M1", λ1)
        fm2 = self._make_mode("M2", λ2)
        b1  = BlockNode(name="B1", ttf=[], failure_modes=[fm1, fm2])
        b1.dist = fm1.dist

        b2 = BlockNode(name="B2", ttf=[])
        b2.dist = Distribution("exponential", {"lambda_": λ3}, aicc=0.0)

        gate = GateNode(name="G", gate_type="series")
        gate.children = [b1, b2]

        expected = math.exp(-(λ1 + λ2 + λ3) * t)
        assert abs(gate.R(t) - expected) < 1e-10

    def test_single_mode_equals_block_direct(self):
        """
        Um único modo de falha deve dar o mesmo R que o bloco direto.
        """
        λ, t = 0.001, 500.0
        fm = self._make_mode("M1", λ)
        b_com_modo = BlockNode(name="B1", ttf=[], failure_modes=[fm])
        b_com_modo.dist = fm.dist

        b_direto = BlockNode(name="B2", ttf=[])
        b_direto.dist = Distribution("exponential", {"lambda_": λ}, aicc=0.0)

        assert abs(b_com_modo.R(t) - b_direto.R(t)) < 1e-10


def test_component_life_curves_follow_fitted_reliability_and_hazard(monkeypatch):
    from rbd import engine

    weibull = make_weibull_block("W", beta=2.0, eta=1000.0)
    exponential = make_exp_block("E", lambda_=0.002)
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: make_gate("series", [weibull, exponential]))

    result = engine.calc("S", {}, t=500.0)
    curves = {block.name: block.life_curve for block in result.blocks_nr}

    for curve in curves.values():
        assert len(curve) == 81
        assert curve[0][0] == 0.0
        assert curve[40][0] == pytest.approx(500.0)

    assert curves["W"][40][1] == pytest.approx(math.exp(-0.25))
    assert curves["W"][40][2] == pytest.approx(0.001)
    assert curves["E"][40][1] == pytest.approx(math.exp(-1))
    assert curves["E"][40][2] == pytest.approx(0.002)


def test_repairable_life_curve_uses_conditional_mission_reliability(monkeypatch):
    from rbd import engine

    block = RepairableBlockNode(
        name="R", ttf=[100.0, 150.0], repair_times=[5.0, 7.0],
        model=CrowAMSAA(lambda_=0.001, beta=1.5),
    )
    monkeypatch.setattr(engine, "build_tree_analytic", lambda raw: make_gate("series", [block]))

    result = engine.calc("S", {}, t=100.0)
    curve = result.blocks_r[0].life_curve
    age = sum(block.ttf)
    assert curve[0] == pytest.approx((0.0, 1.0, block.model.intensity(age)))
    end = curve[-1][0]
    expected_failures = block.model.expected_failures(age + end) - block.model.expected_failures(age)
    assert curve[-1][1] == pytest.approx(math.exp(-expected_failures))
    assert curve[-1][2] == pytest.approx(block.model.intensity(age + end))
