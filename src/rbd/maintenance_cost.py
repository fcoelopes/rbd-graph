"""Otimização do custo de manutenção de um bloco (renovação ou WARA∞)."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Callable

import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq, minimize_scalar


def optimize_replacement_cost(
    reliability: Callable[[float], float],
    preventive_cost: float,
    corrective_cost: float,
    max_interval: float | None = None,
) -> dict:
    """Long-run renewal cost. A legacy max_interval never bounds the policy."""
    cp, cf = preventive_cost, corrective_cost
    if not all(math.isfinite(x) and x > 0 for x in (cp, cf)):
        raise ValueError("Custos devem ser positivos e finitos.")
    if cp >= cf:
        raise ValueError("O custo corretivo deve superar o preventivo para esta política de substituição por idade.")
    if max_interval is not None and not (math.isfinite(max_interval) and max_interval > 0):
        raise ValueError("Limites legados devem ser positivos e finitos.")

    def survival(t):
        try:
            value = float(reliability(float(t)))
        except ArithmeticError as exc:
            raise ValueError("Instabilidade numérica na curva de vida.") from exc
        if not 0 <= value <= 1:
            raise ValueError("A confiabilidade ajustada deve estar entre 0 e 1.")
        return value

    # Find the scale in hours from the fitted distribution itself.
    scale = 1.
    for _ in range(256):
        if survival(scale) > .5:
            scale *= 2
        elif survival(scale/2) <= .5:
            scale /= 2
        else:
            break
    else:
        raise ValueError("Não foi possível determinar a escala da vida útil.")

    # Integrate successive panels to avoid missing a narrow distribution or
    # the entire early part of a long-tailed survival curve.
    edges, areas = [0.], [0.]
    def integrate(a, b):
        if a == b:
            return 0.
        total, err = quad(survival, a, b, epsabs=areas[-1]*1e-13, epsrel=1e-9, limit=150)
        if not math.isfinite(total) or err > 1e-6*max(total, areas[-1]):
            raise ValueError("Não foi possível integrar a curva de vida com precisão.")
        return total

    median = brentq(lambda t: survival(t)-.5, scale/2, scale, xtol=scale*1e-13)
    edge = median
    for _ in range(256):
        # Split at survival quantiles: quadrature on a full octave can miss
        # a very steep transition close to either endpoint.
        start = edges[-1]
        before = areas[-1]
        left, right = survival(start), survival(edge)
        for q in (1-1e-12, .999999, .999, .99, .9, .75, .5, .25, .1, .01, .001, 1e-6, 1e-12):
            if right < q < left:
                cut = brentq(lambda t: survival(t)-q, start, edge, xtol=median*1e-14)
                if edges[-1] < cut < edge:
                    areas.append(areas[-1]+integrate(edges[-1],cut))
                    edges.append(cut)
        areas.append(areas[-1]+integrate(edges[-1],edge))
        edges.append(edge)
        area = areas[-1]-before
        # For any later T, C(T) >= [Cf-(Cf-Cp)R(edge)] / MTTF.
        if survival(edge) <= 1e-12 and area <= 1e-11*areas[-1]:
            break
        edge *= 2
    else:
        raise ValueError("A cauda da distribuição não convergiu para estimar o custo até a falha.")
    mttf = areas[-1]
    if not (0 < mttf < math.inf):
        raise ValueError("Vida média inválida.")
    failure_rate = cf/mttf

    def cost_rate(t):
        idx = bisect_right(edges,t)-1
        duration = areas[idx]+integrate(edges[idx],t)
        if not duration > 0:
            raise ValueError("Duração do ciclo inválida.")
        r = survival(t)
        return (cp*r + cf*(1-r))/duration

    # Below this bound Cp/T alone exceeds the cost of running to failure.
    lower = cp/failure_rate
    best, optimum = failure_rate, None
    if lower < edge:
        steps = max(121, math.ceil(16*math.log2(edge/lower)))
        knots = [x for x in edges if lower < x < edge]
        scan = np.unique(np.r_[np.geomspace(lower, edge, steps), knots])
        rates = [cost_rate(t) for t in scan]
        for i in range(1,len(scan)-1):
            if rates[i] > min(rates[i-1],rates[i+1]) or rates[i] == rates[i-1] == rates[i+1]:
                continue
            fit = minimize_scalar(lambda x: cost_rate(math.exp(x)),
                                  bounds=(math.log(scan[i-1]),math.log(scan[i+1])),
                                  method="bounded",options={"xatol":1e-12})
            if not fit.success:
                raise ValueError("Falha ao refinar a idade de substituição.")
            if fit.fun < best and fit.fun < failure_rate*(1-1e-9):
                best, optimum = float(fit.fun), math.exp(fit.x)

    # The chart is derived after optimization. Include the exact optimum.
    chart_end = 2*(optimum or median)
    points = np.linspace(chart_end/200,chart_end,101)
    if optimum is not None:
        points[50] = optimum
    return {
        "preventive_cost": cp, "corrective_cost": cf,
        "policy": "preventive" if optimum is not None else "run_to_failure",
        "mttf": mttf, "run_to_failure_rate": failure_rate,
        "savings_percent": 100*(failure_rate-best)/failure_rate,
        "optimal_interval": optimum, "minimum_cost_rate": best,
        "max_interval": chart_end, "at_horizon_limit": False,
        "curve": [{"interval":float(t), "cost_rate":float(cost_rate(t))} for t in points],
        "method_note": (
            "Custo médio de longo prazo por hora de operação. Cada troca renova o item. "
            "A busca compara a troca por idade com operar até a falha (Cf/MTTF). "
            "A escala do gráfico é automática e independe da missão."
        ),
    }


def _analyze_block(block, max_interval: float | None) -> dict:
    from rbd.engine import RepairableBlockNode
    from rbd.wara_cost import fit_weibull_kijima_ii, optimize_wara_cost

    if block.custo_pmm is None or block.corrective_cost is None:
        raise ValueError("Cadastre o custo PMM e o custo corretivo no bloco antes de calcular.")
    cp, cf = block.custo_pmm, block.corrective_cost
    repair_policy = block.repair_policy
    q = block.repair_effectiveness_q
    if repair_policy not in {"perfect_repair", "imperfect_kijima_ii"}:
        raise ValueError("Custo de longo prazo disponível para reparo perfeito ou Kijima II; "
                         "reparo mínimo e Kijima I não são cobertos pelo WARA∞.")
    if block.model_type == "repairable_failure_modes":
        raise ValueError("WARA∞ ainda não cobre blocos reparáveis com modos de falha competitivos.")
    if max_interval is not None and not (math.isfinite(max_interval) and max_interval > 0):
        raise ValueError("Limites legados devem ser positivos e finitos.")

    is_history = isinstance(block, RepairableBlockNode)
    if is_history:
        # Crow parameters describe minimal repair. For q<1, refit the
        # intrinsic Weibull by conditional likelihood, retaining saved q.
        q = 0. if repair_policy == "perfect_repair" else q
        censor = (block.observation_end - sum(block.ttf)) if block.observation_end is not None else 0.
        beta, eta = fit_weibull_kijima_ii(block.ttf, q, censor)
        source = "MLE condicional dos TBF (idade inicial zero, q fixo, apenas CM histórica)"
    elif repair_policy == "imperfect_kijima_ii":
        if block.failure_modes or not block.dist:
            raise ValueError("WARA∞ exige uma Weibull de vida intrínseca, sem modos competitivos.")
        if block.dist.dist_type == "weibull":
            beta, eta = block.dist.params["beta"], block.dist.params["eta"]
        elif block.dist.dist_type == "exponential":
            beta, eta = 1., 1./block.dist.params["lambda_"]
        else:
            raise ValueError("WARA∞ exige ajuste Weibull (ou exponencial), não a distribuição atual.")
        source = "Ajuste de vida intrínseca existente (TTF independentes de itens novos)"
    else:
        result = optimize_replacement_cost(block.R, cp, cf, max_interval)
        return {"block": block.name, "model_type": block.model_type,
                "distribution": str(block.dist) if block.dist and not block.failure_modes else "Modos competitivos",
                **result}

    if repair_policy == "perfect_repair" or beta == 1.:
        result = optimize_replacement_cost(lambda t: math.exp(-(t/eta)**beta), cp, cf, max_interval)
        if beta == 1. and q > 0:
            result["method_note"] += " Distribuição exponencial: a idade virtual não altera a intensidade."
        else:
            result["method_note"] += " Reparo perfeito: renovação (q=0)."
    else:
        result = optimize_wara_cost(beta, eta, q, cp, cf)
    result["parameter_source"] = source
    result["method_note"] += f" Parâmetros: {source}. O ajuste é específico desta análise; não modifica RGA/RAM."
    return {"block": block.name, "model_type": block.model_type,
            "distribution": f"Weibull GRP (β={beta:.5g}, η={eta:.5g} h, q={q:.5g})",
            **result}


def analyze_maintenance_cost(raw: dict, block_name: str, max_interval: float | None = None) -> dict:
    from rbd.engine import _collect_nodes, build_tree_analytic

    root = build_tree_analytic(raw)
    lifetime_blocks: list = []
    repairable_blocks: list = []
    _collect_nodes(root, lifetime_blocks, repairable_blocks)
    block = next((item for item in lifetime_blocks + repairable_blocks if item.name == block_name), None)
    if block is None:
        raise ValueError(f"Bloco '{block_name}' não encontrado no sistema.")
    return _analyze_block(block, max_interval)


def analyze_configured_maintenance_costs(raw: dict, max_interval: float | None = None) -> list[dict]:
    """Analisa blocos elegíveis com custos salvos, sem bloquear relatórios
    de modelos fora do escopo. Seleção individual retorna erro explícito.
    """
    import logging
    from rbd.engine import _collect_nodes, build_tree_analytic

    root = build_tree_analytic(raw)
    lifetime_blocks: list = []
    repairable_blocks: list = []
    _collect_nodes(root, lifetime_blocks, repairable_blocks)
    results = []
    seen = set()
    for block in lifetime_blocks + repairable_blocks:
        if block.name in seen or block.custo_pmm is None or block.corrective_cost is None:
            continue
        seen.add(block.name)
        try:
            results.append(_analyze_block(block, max_interval))
        except ValueError as exc:
            # Keep the automatic PDF usable and visibly account for every
            # cost-configured block (explicit selection still fails).
            logging.getLogger(__name__).warning("Custo não calculado para %s: %s", block.name, exc)
            results.append({"block": block.name, "error": str(exc)})
    return results
