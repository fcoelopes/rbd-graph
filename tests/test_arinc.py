"""
test_arinc.py — Validação da alocação ARINC no rbd-graph

Sistema de exemplo: Compressor C-101 (série de 5 componentes)
Contexto: típico de compressor centrífugo em planta petroquímica
TTFs em horas de operação, baseados em ordens de manutenção SAP PM simuladas

Topologia: série (qualquer falha derruba o sistema)
  Selo Mecânico → Mancal Radial → Motor Elétrico → Válvula de Descarga → Instrumentação

MTBF baseline implícito: ~1.648h (sistema série)
Meta MTBF sistema: 2.000h (+21% sobre baseline) — cenário de melhoria gradual
"""
import math
import sys
import pytest

sys.path.insert(0, "src")

from rbd.engine import arinc_allocation

# ─── Fixture: sistema Compressor C-101 ───────────────────────────────────────

RAW = {
    "root_gate": {"name": "G_ROOT"},
    "gates": {
        "G_ROOT": {
            "type": "series",
            "children": [
                {
                    "kind": "block",
                    "name": "Selo_Mecanico",
                    "repairable": False,
                    # TTFs típicos de selo mecânico (h) — componente mais crítico
                    "ttf": [4200, 3800, 5100, 4600, 3900, 4400, 5200, 3700],
                    "suspended": [],
                    "feasibility": 0.6,
                    "r_max": 0.99,
                },
                {
                    "kind": "block",
                    "name": "Mancal_Radial",
                    "repairable": False,
                    # TTFs de mancal — desgaste moderado
                    "ttf": [8500, 9200, 7800, 10100, 8800, 9500, 7600, 9800],
                    "suspended": [],
                    "feasibility": 0.4,
                    "r_max": 0.99,
                },
                {
                    "kind": "block",
                    "name": "Motor_Eletrico",
                    "repairable": False,
                    # TTFs de motor — componente mais robusto
                    "ttf": [15000, 17500, 14200, 16800, 18000, 15500, 16200],
                    "suspended": [],
                    "feasibility": 0.3,
                    "r_max": 0.99,
                },
                {
                    "kind": "block",
                    "name": "Valvula_Descarga",
                    "repairable": False,
                    # TTFs de válvula — criticidade intermediária
                    "ttf": [6100, 5800, 6700, 5500, 6300, 7100, 5900, 6500],
                    "suspended": [],
                    "feasibility": 0.5,
                    "r_max": 0.99,
                },
                {
                    "kind": "block",
                    "name": "Instrumentacao",
                    "repairable": False,
                    # TTFs de instrumentação — componente mais confiável
                    "ttf": [22000, 25000, 19500, 23000, 28000, 21000],
                    "suspended": [],
                    "feasibility": 0.2,
                    "r_max": 0.99,
                },
            ],
        }
    },
}

MTBF_TARGET = 2000.0   # horas — meta do sistema (+21% sobre baseline ~1648h)
T_EVAL      = 4000.0   # instante de avaliação (horas)

@pytest.fixture(scope="module")
def result():
    return arinc_allocation(
        "Compressor_C101",
        RAW,
        t=T_EVAL,
        lambda_system_req=1.0 / MTBF_TARGET,
    )


# ─── Testes de estrutura ──────────────────────────────────────────────────────

def test_retorna_cinco_blocos(result):
    assert len(result.blocks) == 5

def test_nomes_corretos(result):
    nomes = {b.name for b in result.blocks}
    assert nomes == {
        "Selo_Mecanico", "Mancal_Radial", "Motor_Eletrico",
        "Valvula_Descarga", "Instrumentacao",
    }

def test_sistema_correto(result):
    assert result.system == "Compressor_C101"
    assert result.t == T_EVAL


# ─── Testes matemáticos ───────────────────────────────────────────────────────

def test_pesos_somam_um(result):
    total = sum(b.weight for b in result.blocks)
    assert abs(total - 1.0) < 1e-9, f"Soma dos pesos = {total}"

def test_lambda_targets_somam_lambda_req(result):
    total = sum(b.lambda_target for b in result.blocks)
    assert abs(total - result.lambda_system_req) < 1e-12, (
        f"Σλ_alvo = {total:.6e} ≠ λ_req = {result.lambda_system_req:.6e}"
    )

def test_pesos_proporcionais_a_lambda_hist(result):
    """W_i / W_j deve ser igual a λ_hist_i / λ_hist_j para qualquer par."""
    blocks = result.blocks
    for i in range(len(blocks)):
        for j in range(i + 1, len(blocks)):
            ratio_w   = blocks[i].weight       / blocks[j].weight
            ratio_lam = blocks[i].lambda_hist  / blocks[j].lambda_hist
            assert abs(ratio_w - ratio_lam) < 1e-9, (
                f"Proporcionalidade falhou: {blocks[i].name}/{blocks[j].name} "
                f"ratio_w={ratio_w:.6f} ratio_lam={ratio_lam:.6f}"
            )

def test_mtbf_target_consistente_com_lambda_target(result):
    for b in result.blocks:
        expected = 1.0 / b.lambda_target
        assert abs(b.mtbf_target - expected) < 1e-3, (
            f"{b.name}: MTBF_target={b.mtbf_target:.2f} ≠ 1/λ_target={expected:.2f}"
        )

def test_gap_consistente(result):
    for b in result.blocks:
        expected_gap = b.mtbf_target - b.mtbf_current
        assert abs(b.gap - expected_gap) < 1e-3, (
            f"{b.name}: gap={b.gap:.2f} ≠ MTBF_target - MTBF_current={expected_gap:.2f}"
        )

def test_lambda_system_hist_igual_soma_lambdas(result):
    soma = sum(b.lambda_hist for b in result.blocks)
    assert abs(result.lambda_system_hist - soma) < 1e-12

def test_mtbf_system_hist_consistente(result):
    expected = 1.0 / result.lambda_system_hist
    assert abs(result.mtbf_system_hist - expected) < 1e-3

def test_lambda_system_req_consistente(result):
    expected = 1.0 / MTBF_TARGET
    assert abs(result.lambda_system_req - expected) < 1e-12


# ─── Testes de domínio (confiabilidade industrial) ────────────────────────────

def test_selo_mecanico_maior_peso(result):
    """Selo mecânico tem os menores TTFs → maior λ_hist → maior peso."""
    pesos = {b.name: b.weight for b in result.blocks}
    assert pesos["Selo_Mecanico"] == max(pesos.values()), (
        f"Esperado Selo_Mecanico com maior peso, obtido: {pesos}"
    )

def test_instrumentacao_menor_peso(result):
    """Instrumentação tem os maiores TTFs → menor λ_hist → menor peso."""
    pesos = {b.name: b.weight for b in result.blocks}
    assert pesos["Instrumentacao"] == min(pesos.values())

def test_ordenacao_por_peso_decrescente(result):
    pesos = [b.weight for b in result.blocks]
    assert pesos == sorted(pesos, reverse=True), "Blocos devem estar ordenados por peso ↓"

def test_todos_gaps_positivos_meta_acima_baseline(result):
    """
    Meta de 2000h > baseline de ~1648h.
    Sistema série com meta acima do histórico →
    todos os blocos precisam melhorar → todos os gaps devem ser positivos.
    """
    for b in result.blocks:
        assert b.gap > 0, (
            f"{b.name}: gap={b.gap:.0f}h deveria ser > 0 com meta acima do baseline"
        )

def test_lambda_hist_positiva_e_finita(result):
    for b in result.blocks:
        assert b.lambda_hist > 0 and math.isfinite(b.lambda_hist), (
            f"{b.name}: lambda_hist={b.lambda_hist}"
        )

def test_verificacao_arinc_infografico():
    """
    Replica o exemplo do infográfico ARINC (sistema de sinalização).
    Valida a fórmula central com valores conhecidos.

    Sistema: λ_req = 2e-5 f/h (MTBF = 50.000h)
    5 subsistemas com λ_hist conhecidas
    """
    raw_ex = {
        "root_gate": {"name": "G"},
        "gates": {
            "G": {
                "type": "series",
                "children": [
                    # TTFs sintéticos para forçar λ_hist ≈ valores do infográfico
                    # CPU: λ_hist ≈ 4e-6 → MTTF ≈ 250.000h
                    {"kind":"block","name":"CPU",          "repairable":False,
                     "ttf":[250000,240000,260000],"suspended":[],"feasibility":0.5,"r_max":0.99},
                    # Field Elements: λ_hist ≈ 6e-6 → MTTF ≈ 166.667h
                    {"kind":"block","name":"Field_Elements","repairable":False,
                     "ttf":[167000,160000,173000],"suspended":[],"feasibility":0.5,"r_max":0.99},
                    # Communication: λ_hist ≈ 2.5e-6 → MTTF ≈ 400.000h
                    {"kind":"block","name":"Communication", "repairable":False,
                     "ttf":[400000,390000,410000],"suspended":[],"feasibility":0.5,"r_max":0.99},
                    # Power Supply: λ_hist ≈ 1.5e-6 → MTTF ≈ 666.667h
                    {"kind":"block","name":"Power_Supply",  "repairable":False,
                     "ttf":[667000,650000,680000],"suspended":[],"feasibility":0.5,"r_max":0.99},
                    # HMI: λ_hist ≈ 1e-6 → MTTF ≈ 1.000.000h
                    {"kind":"block","name":"HMI",           "repairable":False,
                     "ttf":[1000000,990000,1010000],"suspended":[],"feasibility":0.5,"r_max":0.99},
                ]
            }
        }
    }

    r = arinc_allocation("Signaling", raw_ex, t=1000.0, lambda_system_req=2e-5)

    # Pesos esperados do infográfico (aproximados)
    expected_weights = {
        "CPU":           0.2667,
        "Field_Elements":0.4000,
        "Communication": 0.1667,
        "Power_Supply":  0.1000,
        "HMI":           0.0667,
    }

    weights = {b.name: b.weight for b in r.blocks}
    for name, w_exp in expected_weights.items():
        assert abs(weights[name] - w_exp) < 0.01, (
            f"{name}: peso={weights[name]:.4f} esperado≈{w_exp:.4f}"
        )

# Regressões: a meta deve ser validada na mesma topologia usada pelo cálculo RBD.
from rbd.engine import BlockNode, FailureModeNode, GateNode, arinc_ic_allocation
from rbd.models import Distribution


def _exp_block(name: str, rate: float, *, feasibility: float = 0.5,
               r_max: float = 1.0, modes: bool = False) -> BlockNode:
    dist = Distribution("exponential", {"lambda_": rate}, 0.0)
    block = BlockNode(name=name, ttf=[], dist=dist, feasibility=feasibility, r_max=r_max)
    if modes:
        block.failure_modes = [
            FailureModeNode(name=f"M{i}", ttf=[], dist=dist) for i in range(2)
        ]
    return block


def _allocation_for_tree(monkeypatch, root: GateNode, target_rate: float = 0.001):
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)
    classic = arinc_allocation("Teste", {}, t=100.0, lambda_system_req=target_rate)
    ic = arinc_ic_allocation("Teste", {}, t=100.0, lambda_system_req=target_rate)
    return classic, ic


def test_arinc_parallel_uses_real_topology(monkeypatch):
    a = _exp_block("A", 0.002)
    b = _exp_block("B", 0.001)
    root = GateNode("G", "parallel", children=[a, b])
    classic, ic = _allocation_for_tree(monkeypatch, root)
    expected_mttf = 1 / 0.002 + 1 / 0.001 - 1 / 0.003
    assert classic.mtbf_system_hist == pytest.approx(expected_mttf, rel=1e-4)
    assert classic.R_system_allocated == pytest.approx(math.exp(-0.1), abs=1e-9)
    assert ic.R_system_allocated == pytest.approx(math.exp(-0.1), abs=1e-9)
    classic_rates = {item.name: item.lambda_target for item in classic.blocks}
    assert sum(classic_rates.values()) != pytest.approx(0.001)


def test_arinc_ic_excluded_block_remains_at_current_reliability(monkeypatch):
    active = _exp_block("Ativo", 0.002)
    excluded = _exp_block("Excluido", 0.0002, feasibility=0.9)
    root = GateNode("G", "series", children=[active, excluded])
    _, ic = _allocation_for_tree(monkeypatch, root)
    assert ic.R_system_allocated == pytest.approx(math.exp(-0.1), abs=1e-9)
    assert ic.blocks_active[0].lambda_target == pytest.approx(0.0008, rel=1e-8)
    assert ic.blocks_excluded[0].R_target is None
    assert ic.blocks_excluded[0].lambda_target is None
    assert ic.blocks_excluded[0].R_current == pytest.approx(math.exp(-0.02))


def test_arinc_ic_rejects_unreachable_goal_with_excluded_block(monkeypatch):
    root = GateNode("G", "series", children=[
        _exp_block("Ativo", 0.002),
        _exp_block("Excluido", 0.002, feasibility=0.9),
    ])
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)
    with pytest.raises(ValueError, match="inviável"):
        arinc_ic_allocation("Teste", {}, t=100, lambda_system_req=0.001)


def test_arinc_competing_modes_use_combined_reliability(monkeypatch):
    root = GateNode("G", "series", children=[_exp_block("Modos", 0.001, modes=True)])
    classic, ic = _allocation_for_tree(monkeypatch, root)
    assert classic.blocks[0].mtbf_current == pytest.approx(500, rel=1e-4)
    assert ic.blocks_active[0].mtbf_current == pytest.approx(500, rel=1e-4)


def test_arinc_ic_respects_r_max_and_rejects_unreachable_goal(monkeypatch):
    root = GateNode("G", "series", children=[_exp_block("Limitado", 0.002, r_max=0.9)])
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)
    with pytest.raises(ValueError, match="inviável"):
        arinc_ic_allocation("Teste", {}, t=100, lambda_system_req=0.0001)


def test_arinc_ic_redistributes_when_one_block_reaches_r_max(monkeypatch):
    root = GateNode("G", "series", children=[
        _exp_block("Limitado", 0.002, r_max=0.92),
        _exp_block("Livre", 0.001),
    ])
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)
    ic = arinc_ic_allocation("Teste", {}, t=100, lambda_system_req=0.001)
    targets = {item.name: item.R_target for item in ic.blocks_active}
    assert targets["Limitado"] == pytest.approx(0.92)
    assert targets["Livre"] > targets["Limitado"]
    assert ic.R_system_allocated == pytest.approx(math.exp(-0.1), abs=1e-9)


def test_arinc_ic_pdf_accepts_excluded_blocks_without_targets(monkeypatch):
    from rbd.report import generate_report_pdf

    root = GateNode("G", "series", children=[
        _exp_block("Ativo", 0.002),
        _exp_block("Excluido", 0.0002, feasibility=0.9),
    ])
    monkeypatch.setattr("rbd.engine.build_tree_analytic", lambda raw: root)
    ic = arinc_ic_allocation("Teste", {}, t=100, lambda_system_req=0.001)
    pdf = generate_report_pdf(
        system_name="Teste",
        t=100.0,
        svg_str="<svg width='10' height='10' xmlns='http://www.w3.org/2000/svg'></svg>",
        metrics={
            block.name: {
                "R_t": block.R(100), "mttf": 1 / (0.002 if block.name == "Ativo" else 0.0002),
                "dist_str": "Exp", "repairable": False, "availability": block.R(100),
                "ib": 1.0, "ci": 0.5,
            }
            for block in root.children
        },
        R_sys=root.R(100),
        arinc_data=ic.model_dump(),
    )
    assert pdf.startswith(b"%PDF")
