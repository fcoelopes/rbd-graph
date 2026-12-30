"""Otimização da política de substituição preventiva por idade de um bloco."""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
from scipy.integrate import quad
from scipy.optimize import minimize_scalar


def optimize_replacement_cost(
    reliability: Callable[[float], float],
    preventive_cost: float,
    corrective_cost: float,
    max_interval: float,
) -> dict:
    """Minimiza custo esperado por hora no horizonte informado.

    Cada ciclo termina por falha (custo corretivo) ou por substituição
    preventiva na idade T. A duração média do ciclo é integral_0^T R(u)du.
    Custos devem incluir todos os itens relevantes à comparação, na mesma moeda.
    """
    values = (preventive_cost, corrective_cost, max_interval)
    if not all(math.isfinite(value) and value > 0 for value in values):
        raise ValueError("Custos e horizonte devem ser números positivos e finitos.")
    if preventive_cost >= corrective_cost:
        raise ValueError("O custo corretivo deve superar o preventivo para esta política de substituição por idade.")

    lower = max_interval / 10000

    def cost_rate(interval: float) -> float:
        survival = float(reliability(interval))
        if not math.isfinite(survival) or not 0 <= survival <= 1:
            raise ValueError("A confiabilidade ajustada deve estar entre 0 e 1.")
        duration, _ = quad(reliability, 0, interval, epsrel=1e-6, limit=100)
        if duration <= 0 or not math.isfinite(duration):
            raise ValueError("Não foi possível calcular a duração média do ciclo.")
        return (preventive_cost * survival + corrective_cost * (1 - survival)) / duration

    # Busca ampla antes do refinamento para não presumir unimodalidade.
    scan = np.geomspace(lower, max_interval, 121)
    rates = [cost_rate(float(point)) for point in scan]
    candidates = [(float(scan[0]), rates[0]), (float(scan[-1]), rates[-1])]
    for index in range(1, len(scan) - 1):
        if rates[index] <= rates[index - 1] and rates[index] <= rates[index + 1]:
            refined = minimize_scalar(cost_rate, bounds=(float(scan[index - 1]), float(scan[index + 1])), method="bounded")
            if refined.success:
                candidates.append((float(refined.x), float(refined.fun)))
    optimum, minimum = min(candidates, key=lambda item: item[1])
    at_limit = math.isclose(optimum, max_interval, rel_tol=1e-8) or math.isclose(optimum, lower, rel_tol=1e-8)

    # Amostragem uniforme para um eixo de horas legível no frontend e no PDF.
    points = np.linspace(lower, max_interval, 101)
    curve = [{"interval": float(point), "cost_rate": cost_rate(float(point))} for point in points]
    return {
        "preventive_cost": preventive_cost,
        "corrective_cost": corrective_cost,
        "max_interval": max_interval,
        "optimal_interval": optimum,
        "minimum_cost_rate": minimum,
        "at_horizon_limit": at_limit,
        "curve": curve,
        "method_note": (
            "Substituição preventiva por idade. C(T) = [Cp·R(T) + Cf·(1−R(T))] / ∫₀ᵀ R(u)du; "
            "custos por hora de operação, ciclos independentes e restauração a novo após cada substituição. "
            "O mínimo é buscado somente no horizonte informado."
        ),
    }


def analyze_maintenance_cost(raw: dict, block_name: str, max_interval: float) -> dict:
    from rbd.engine import _collect_nodes, build_tree_analytic

    root = build_tree_analytic(raw)
    lifetime_blocks: list = []
    repairable_blocks: list = []
    _collect_nodes(root, lifetime_blocks, repairable_blocks)
    block = next((item for item in lifetime_blocks if item.name == block_name), None)
    if block is None:
        if any(item.name == block_name for item in repairable_blocks):
            raise ValueError("O modelo reparável requer uma política de manutenção própria; substituição por idade não se aplica.")
        raise ValueError(f"Bloco '{block_name}' não encontrado no sistema.")
    if block.model_type.startswith("repairable"):
        raise ValueError("O modelo reparável requer uma política própria; substituição por idade não se aplica.")
    if block.custo_pmm is None or block.corrective_cost is None:
        raise ValueError("Cadastre o custo PMM e o custo corretivo no bloco antes de calcular.")
    result = optimize_replacement_cost(block.R, block.custo_pmm, block.corrective_cost, max_interval)
    return {"block": block.name, "model_type": block.model_type, "distribution": str(block.dist) if block.dist else "Modos competitivos", **result}


def analyze_configured_maintenance_costs(raw: dict, max_interval: float) -> list[dict]:
    """Analisa todos os blocos não reparáveis com ambos os custos cadastrados."""
    from rbd.engine import _collect_nodes, build_tree_analytic

    root = build_tree_analytic(raw)
    lifetime_blocks: list = []
    repairable_blocks: list = []
    _collect_nodes(root, lifetime_blocks, repairable_blocks)
    results = []
    for block in lifetime_blocks:
        if block.model_type.startswith("repairable") or block.custo_pmm is None or block.corrective_cost is None:
            continue
        analysis = optimize_replacement_cost(
            block.R, block.custo_pmm, block.corrective_cost, max_interval
        )
        results.append({
            "block": block.name,
            "model_type": block.model_type,
            "distribution": str(block.dist) if block.dist else "Modos competitivos",
            **analysis,
        })
    return results
