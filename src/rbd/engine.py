"""
engine.py — Fitting, R(t), Crow-AMSAA, koon otimizado e propagação pelo grafo
"""
from __future__ import annotations

import math
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from functools import partial

import numpy as np
from scipy.optimize import brentq, minimize
from scipy.stats import norm as _norm

from rbd.models import (
    AICcEntry, BlockCalcResult, BlockMetrics,
    BlockRGAResult, CalcResponse, CrowAMSAA,
    Distribution, FailureModeCalcResult, RGAMetrics,
    RepairDistribution, SystemMetrics,
)

warnings.filterwarnings("ignore", category=RuntimeWarning)

# ─────────────────────────────────────────────────────────────────────────────
# FITTING — não reparável
# ─────────────────────────────────────────────────────────────────────────────

AD_WARN_THRESHOLD = 0.752


def fit_best(ttf: list[float]) -> tuple[Distribution, list[AICcEntry], bool]:
    from reliability.Fitters import (
        Fit_Weibull_2P, Fit_Exponential_1P,
        Fit_Normal_2P, Fit_Lognormal_2P,
    )
    kw = dict(failures=ttf, show_probability_plot=False, print_results=False)
    candidates: list[tuple[float, Distribution, float]] = []

    for cls, build in [
        (Fit_Weibull_2P,     lambda r: Distribution("weibull",     {"beta": r.beta,  "eta": r.alpha},  r.AICc)),
        (Fit_Exponential_1P, lambda r: Distribution("exponential", {"lambda_": r.Lambda},               r.AICc)),
        (Fit_Normal_2P,      lambda r: Distribution("normal",      {"mu": r.mu, "sigma": r.sigma},      r.AICc)),
        (Fit_Lognormal_2P,   lambda r: Distribution("lognormal",   {"mu_ln": r.mu, "sigma_ln": r.sigma},r.AICc)),
    ]:
        try:
            r = cls(**kw)
            candidates.append((float(r.AICc), build(r), float(r.AD)))
        except Exception:
            pass

    if not candidates:
        raise RuntimeError("Nenhuma distribuição convergiu para os TTFs fornecidos.")

    best_aicc, best_dist, best_ad = min(candidates, key=lambda x: x[0])
    aicc_table = [
        AICcEntry(
            dist_type=d.dist_type, aicc=d.aicc, ad=ad,
            ad_warn=ad > AD_WARN_THRESHOLD,
            selected=(d.dist_type == best_dist.dist_type),
        )
        for _, d, ad in sorted(candidates, key=lambda x: x[0])
    ]
    return best_dist, aicc_table, best_ad > AD_WARN_THRESHOLD


# ─────────────────────────────────────────────────────────────────────────────
# FITTING — repair times (mesmo pipeline do TTF)
# ─────────────────────────────────────────────────────────────────────────────

def fit_repair(repair_times: list[float]) -> RepairDistribution:
    """
    Ajusta distribuição aos tempos de reparo via MLE.
    Seleciona por AICc — mesmo pipeline dos TTFs.
    Lognormal é tipicamente a melhor para repair times,
    mas deixamos o AICc decidir.
    """
    from reliability.Fitters import (
        Fit_Weibull_2P, Fit_Exponential_1P,
        Fit_Normal_2P, Fit_Lognormal_2P,
    )
    kw = dict(failures=repair_times, show_probability_plot=False, print_results=False)
    candidates = []

    for cls, build in [
        (Fit_Lognormal_2P,   lambda r: ("lognormal",   {"mu_ln": r.mu,   "sigma_ln": r.sigma}, r.AICc)),
        (Fit_Weibull_2P,     lambda r: ("weibull",     {"beta": r.beta,  "eta": r.alpha},       r.AICc)),
        (Fit_Exponential_1P, lambda r: ("exponential", {"lambda_": r.Lambda},                    r.AICc)),
        (Fit_Normal_2P,      lambda r: ("normal",      {"mu": r.mu,      "sigma": r.sigma},      r.AICc)),
    ]:
        try:
            r = cls(**kw)
            dist_type, params, aicc = build(r)
            candidates.append((aicc, dist_type, params))
        except Exception:
            pass

    if not candidates:
        # Fallback: usa média simples
        mean = float(np.mean(repair_times))
        return RepairDistribution(
            dist_type="exponential",
            params={"lambda_": 1.0 / mean},
            aicc=float("inf"),
            mean=mean,
            selected_by="fallback",
        )

    best_aicc, best_type, best_params = min(candidates, key=lambda x: x[0])

    # Calcula média analítica da distribuição selecionada
    mean = _repair_mean(best_type, best_params)

    return RepairDistribution(
        dist_type=best_type,
        params=best_params,
        aicc=best_aicc,
        mean=mean,
        selected_by="AICc",
    )


def _repair_mean(dist_type: str, params: dict) -> float:
    """Média analítica de cada distribuição de reparo."""
    match dist_type:
        case "exponential":
            return 1.0 / params["lambda_"]
        case "weibull":
            return params["eta"] * math.gamma(1 + 1 / params["beta"])
        case "normal":
            return params["mu"]
        case "lognormal":
            return math.exp(params["mu_ln"] + 0.5 * params["sigma_ln"] ** 2)
    return float("nan")


def _repair_dist_str(rd: RepairDistribution) -> str:
    p = rd.params
    match rd.dist_type:
        case "weibull":
            return f"Weibull(β={p['beta']:.4f}, η={p['eta']:.4f})"
        case "exponential":
            return f"Exponential(λ={p['lambda_']:.6g})"
        case "normal":
            return f"Normal(μ={p['mu']:.4f}, σ={p['sigma']:.4f})"
        case "lognormal":
            return f"Lognormal(μ_ln={p['mu_ln']:.4f}, σ_ln={p['sigma_ln']:.4f})"
    return "?"


# ─────────────────────────────────────────────────────────────────────────────
# FITTING — Crow-AMSAA
# ─────────────────────────────────────────────────────────────────────────────

def fit_crow_amsaa(times_between_failures: list[float]) -> CrowAMSAA:
    tbf = list(times_between_failures)
    n   = len(tbf)
    if n < 2:
        raise ValueError("Crow-AMSAA requer ao menos 2 tempos entre falhas.")

    T   = np.cumsum(tbf)
    T_n = float(T[-1])

    try:
        sum_ln = float(np.sum(np.log(T_n / T[:-1])))
        if sum_ln <= 0:
            raise ValueError
        beta    = n / sum_ln
        lambda_ = n / (T_n ** beta)
        return CrowAMSAA(lambda_=lambda_, beta=beta)
    except Exception:
        from scipy.optimize import minimize as _min
        def neg_loglik(params):
            lam, b = params
            if lam <= 0 or b <= 0:
                return 1e12
            return -(n * np.log(lam) + n * np.log(b) +
                     (b - 1) * np.sum(np.log(T)) - lam * T_n ** b)
        res = _min(neg_loglik, x0=[n / T_n, 1.0], method="Nelder-Mead")
        if not res.success:
            raise RuntimeError("Fitting Crow-AMSAA não convergiu.")
        return CrowAMSAA(lambda_=res.x[0], beta=res.x[1])


# ─────────────────────────────────────────────────────────────────────────────
# MÉTRICAS — não reparável
# ─────────────────────────────────────────────────────────────────────────────

def _mttf(R_func) -> float:
    t_max = 1.0
    for _ in range(60):
        if R_func(t_max) < 1e-6:
            break
        t_max *= 2.0
    ts = np.linspace(0, t_max, 10_000)
    rs = np.array([R_func(float(t)) for t in ts])
    return float(np.trapezoid(rs, ts))


def _bx_life(R_func, bx: float) -> float:
    target = 1.0 - bx / 100.0
    if target <= 0:
        return 0.0
    t_hi = 1.0
    for _ in range(60):
        if R_func(t_hi) < target:
            break
        t_hi *= 2.0
    else:
        return float("inf")
    try:
        return float(brentq(lambda t: R_func(t) - target, 0.0, t_hi, xtol=1e-3))
    except ValueError:
        return float("nan")


def _hazard(R_func, t: float, dt: float = 1e-3) -> float:
    r = R_func(t)
    if r <= 0:
        return float("inf")
    r_fwd = R_func(t + dt)
    r_bwd = R_func(max(t - dt, 0.0))
    return float(-(r_fwd - r_bwd) / (2 * dt * r))


def _birnbaum(root: "GateNode", block: "BlockNode", t: float, delta: float = 1e-4) -> float:
    r_i  = block.dist.R(t)
    r_hi = min(r_i + delta, 1.0)
    r_lo = max(r_i - delta, 0.0)
    if r_hi == r_lo:
        return 0.0
    try:
        block._override_r = r_hi
        sys_hi = root.R(t)
        block._override_r = r_lo
        sys_lo = root.R(t)
    finally:
        block._override_r = None
    return (sys_hi - sys_lo) / (r_hi - r_lo)


def _birnbaum_avail(root: "GateNode", block: "RepairableBlockNode", delta: float = 1e-4) -> float:
    a_i  = block.availability
    a_hi = min(a_i + delta, 1.0)
    a_lo = max(a_i - delta, 0.0)
    if a_hi == a_lo:
        return 0.0
    try:
        block._override_a = a_hi
        sys_hi = root.A()
        block._override_a = a_lo
        sys_lo = root.A()
    finally:
        block._override_a = None
    return (sys_hi - sys_lo) / (a_hi - a_lo)


# ─────────────────────────────────────────────────────────────────────────────
# k-out-of-n — binomial (idênticos) + Event Space paralelo (não-idênticos)
# ─────────────────────────────────────────────────────────────────────────────

def _all_identical(rs: list[float], tol: float = 1e-9) -> bool:
    return all(abs(r - rs[0]) < tol for r in rs)


def _koon_binomial(R: float, k: int, n: int) -> float:
    """Fórmula binomial exata — O(n). Apenas para componentes idênticos."""
    from math import comb
    total = 0.0
    for i in range(k, n + 1):
        total += comb(n, i) * (R ** i) * ((1 - R) ** (n - i))
    return total


def _event_space_chunk(masks: range, rs: list[float], k: int) -> float:
    """Processa um subconjunto de máscaras — executado em worker."""
    total = 0.0
    for mask in masks:
        if bin(mask).count("1") >= k:
            p = 1.0
            for i, r in enumerate(rs):
                p *= r if (mask >> i) & 1 else (1.0 - r)
            total += p
    return total


def _event_space(rs: list[float], k: int) -> float:
    """
    Event Space Method com paralelismo automático.

    - Componentes idênticos   → binomial O(n)
    - n ≤ 20                  → serial (overhead de processo não compensa)
    - n > 20, não-idênticos   → ProcessPoolExecutor dividindo as máscaras
    """
    n = len(rs)

    # Binomial para idênticos — O(n)
    if _all_identical(rs):
        return _koon_binomial(rs[0], k, n)

    total_masks = 1 << n  # 2^n

    # Serial para n pequeno
    if n <= 20:
        return _event_space_chunk(range(total_masks), rs, k)

    # Paralelo para n > 20
    import os
    n_workers = min(os.cpu_count() or 4, 8)
    chunk_size = max(1, total_masks // n_workers)
    chunks = [
        range(i, min(i + chunk_size, total_masks))
        for i in range(0, total_masks, chunk_size)
    ]

    total = 0.0
    with ProcessPoolExecutor(max_workers=n_workers) as ex:
        futs = [ex.submit(_event_space_chunk, chunk, rs, k) for chunk in chunks]
        for fut in as_completed(futs):
            total += fut.result()
    return total


# ─────────────────────────────────────────────────────────────────────────────
# NÓS DA ÁRVORE
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class FailureModeNode:
    """Modo de falha de um bloco — tem distribuição própria ajustada por AICc."""
    name:       str
    ttf:        list[float]
    dist:       Distribution | None = None
    aicc_table: list[AICcEntry]     = field(default_factory=list)
    ad_warn:    bool                = False

    def fit(self):
        self.dist, self.aicc_table, self.ad_warn = fit_best(self.ttf)

    def R(self, t: float) -> float:
        if self.dist is None:
            raise RuntimeError(f"Modo '{self.name}' não foi ajustado.")
        return self.dist.R(t)


@dataclass
class BlockNode:
    name:          str
    ttf:           list[float]
    dist:          Distribution | None       = None
    aicc_table:    list[AICcEntry]           = field(default_factory=list)
    ad_warn:       bool                      = False
    feasibility:   float                     = 0.5
    r_max:         float                     = 1.0
    failure_modes: list[FailureModeNode]     = field(default_factory=list)
    _override_r:   float | None              = field(default=None, repr=False)

    def fit(self):
        if self.failure_modes:
            if self.ttf:
                import warnings as _w
                _w.warn(f"Bloco '{self.name}' tem TTF e modos de falha — TTF ignorado, usando modos de falha.")
            for fm in self.failure_modes:
                fm.fit()
            best_mode = min(self.failure_modes, key=lambda m: m.dist.aicc)
            self.dist       = best_mode.dist
            self.aicc_table = best_mode.aicc_table
            self.ad_warn    = any(m.ad_warn for m in self.failure_modes)
        elif self.ttf:
            self.dist, self.aicc_table, self.ad_warn = fit_best(self.ttf)
        else:
            raise RuntimeError(
                f"Bloco '{self.name}' não tem TTF nem modos de falha. "
                "Adicione TTFs com 'rbd block add' ou modos de falha com 'rbd block mode-add'."
            )

    def R(self, t: float) -> float:
        if self._override_r is not None:
            return self._override_r
        if self.failure_modes:
            # Riscos competitivos: R_bloco = ∏ R_modo_i
            result = 1.0
            for fm in self.failure_modes:
                result *= fm.R(t)
            return result
        if self.dist is None:
            raise RuntimeError(f"Bloco '{self.name}' não foi ajustado.")
        return self.dist.R(t)


@dataclass
class RepairableBlockNode:
    name:         str
    ttf:          list[float]
    repair_times: list[float]
    model:        CrowAMSAA | None = None
    repair_dist:  RepairDistribution | None = None
    _override_a:  float | None = field(default=None, repr=False)

    def fit(self):
        self.model       = fit_crow_amsaa(self.ttf)
        self.repair_dist = fit_repair(self.repair_times)

    @property
    def mttr(self) -> float:
        """MTTR da distribuição ajustada (média analítica)."""
        if self.repair_dist is not None:
            return self.repair_dist.mean
        return float(np.mean(self.repair_times))

    @property
    def mttf_current(self) -> float:
        return self.model.mttf_at(sum(self.ttf))

    @property
    def availability(self) -> float:
        if self._override_a is not None:
            return self._override_a
        mttf = self.mttf_current
        mttr = self.mttr
        return mttf / (mttf + mttr)

    def A(self) -> float:
        return self.availability


@dataclass
class GateNode:
    name:      str
    gate_type: str
    k:         int = 1
    children:  list = field(default_factory=list)

    def _dominant_type(self) -> str:
        for c in self.children:
            if isinstance(c, BlockNode):
                return "nr"
            if isinstance(c, RepairableBlockNode):
                return "r"
            if isinstance(c, GateNode):
                return c._dominant_type()
        return "nr"

    def R(self, t: float) -> float:
        rs = [c.R(t) for c in self.children]
        return self._combine(rs)

    def A(self) -> float:
        avs = [c.A() for c in self.children]
        return self._combine(avs)

    def _combine(self, values: list[float]) -> float:
        match self.gate_type:
            case "series":
                result = 1.0
                for v in values:
                    result *= v
                return result
            case "parallel":
                result = 1.0
                for v in values:
                    result *= (1.0 - v)
                return 1.0 - result
            case "koon":
                return _event_space(values, self.k)
        raise ValueError(f"Tipo de gate desconhecido: {self.gate_type!r}")


# ─────────────────────────────────────────────────────────────────────────────
# BUILDER
# ─────────────────────────────────────────────────────────────────────────────

def build_tree(raw: dict) -> GateNode:
    gates_raw = raw["gates"]

    def _get_raw_kinds(name: str) -> set:
        g = gates_raw[name]
        kinds = set()
        for child in g.get("children", []):
            if child["kind"] == "block":
                kinds.add("r" if child.get("repairable") else "nr")
            elif child["kind"] == "gate":
                kinds |= _get_raw_kinds(child["name"])
        return kinds

    def _check_raw(name: str, visited: set):
        if name in visited:
            return
        visited.add(name)
        g = gates_raw[name]
        kinds = set()
        for child in g.get("children", []):
            if child["kind"] == "block":
                kinds.add("r" if child.get("repairable") else "nr")
            elif child["kind"] == "gate":
                _check_raw(child["name"], visited)
                kinds |= _get_raw_kinds(child["name"])
        if len(kinds) > 1:
            raise ValueError(
                f"Gate '{name}' mistura componentes reparáveis e não reparáveis. "
                "Separe em subsistemas homogêneos."
            )

    _check_raw(raw["root_gate"]["name"], set())

    cache: dict[str, GateNode] = {}

    def resolve_gate(name: str) -> GateNode:
        if name in cache:
            return cache[name]
        g_raw = gates_raw[name]
        node  = GateNode(name=name, gate_type=g_raw["type"], k=g_raw.get("k") or 1)
        cache[name] = node
        for child in g_raw.get("children", []):
            if child["kind"] == "block":
                if child.get("repairable"):
                    b = RepairableBlockNode(
                        name=child["name"],
                        ttf=child["ttf"],
                        repair_times=child["repair_times"],
                    )
                else:
                    failure_modes = [
                        FailureModeNode(name=fm["name"], ttf=fm["ttf"])
                        for fm in child.get("failure_modes") or []
                    ]
                    b = BlockNode(
                        name=child["name"],
                        ttf=child["ttf"],
                        feasibility=float(child.get("feasibility") or 0.5),
                        r_max=float(child.get("r_max") or 1.0),
                        failure_modes=failure_modes,
                    )
                b.fit()
                node.children.append(b)
            elif child["kind"] == "gate":
                node.children.append(resolve_gate(child["name"]))
        return node

    return resolve_gate(raw["root_gate"]["name"])


# ─────────────────────────────────────────────────────────────────────────────
# CÁLCULO PRINCIPAL
# ─────────────────────────────────────────────────────────────────────────────

def calc(
    system_name: str,
    raw:         dict,
    t:           float,
    bx:          float = 10.0,
    curve_ts:    list[float] | None = None,
) -> CalcResponse:

    root     = build_tree(raw)
    dominant = root._dominant_type()

    all_nr: list[BlockNode]           = []
    all_r:  list[RepairableBlockNode] = []
    _collect_nodes(root, all_nr, all_r)

    # ── Sistema não reparável ─────────────────────────────────────────────
    if dominant == "nr":
        R_sys = root.R(t)
        F_sys = 1.0 - R_sys
        parent_map = _block_parent_map(root)

        block_results = []
        for b in all_nr:
            R_b   = lambda t_, _b=b: _b.R(t_)
            ib    = _birnbaum(root, b, t)
            F_i   = 1.0 - b.R(t)
            ci    = (ib * F_i / F_sys) if F_sys > 0 else 0.0
            gate_parent = parent_map.get(b.name)
            R_equip = gate_parent.R(t) if gate_parent else R_sys

            fm_results = [
                FailureModeCalcResult(
                    name=fm.name,
                    dist=str(fm.dist),
                    R_t=fm.R(t),
                    aicc_table=fm.aicc_table,
                    ad_warn=fm.ad_warn,
                )
                for fm in b.failure_modes
            ]

            block_results.append(BlockCalcResult(
                name=b.name,
                dist=str(b.dist) if not b.failure_modes else
                     f"Competing Failures ({len(b.failure_modes)} modos)",
                R_t=b.R(t),
                aicc_table=b.aicc_table,
                ad_warn=b.ad_warn,
                metrics=BlockMetrics(
                    mttf=_mttf(R_b),
                    bx_life=_bx_life(R_b, bx),
                    bx=bx,
                    hazard_t=_hazard(R_b, t),
                    birnbaum_importance=ib,
                    criticality_importance=ci,
                    R_equipamento=R_equip,
                    R_sistema=R_sys,
                ),
                failure_modes=fm_results,
            ))
        block_results.sort(key=lambda b: b.metrics.criticality_importance, reverse=True)

        R_sys_func = lambda t_: root.R(t_)
        curve = [(ct, root.R(ct)) for ct in curve_ts] if curve_ts else None

        return CalcResponse(
            system=system_name, t=t,
            R=R_sys, F=F_sys,
            blocks_nr=block_results,
            metrics=SystemMetrics(
                metric_type="reliability", value=R_sys,
                mttf=_mttf(R_sys_func),
                bx_life=_bx_life(R_sys_func, bx), bx=bx,
            ),
            curve=curve,
        )

    # ── Sistema reparável ─────────────────────────────────────────────────
    A_sys = root.A()
    U_sys = 1.0 - A_sys

    rga_results = []
    for b in all_r:
        ib   = _birnbaum_avail(root, b)
        U_i  = 1.0 - b.availability
        ci   = (ib * U_i / U_sys) if U_sys > 0 else 0.0
        t_op = sum(b.ttf)
        rga_results.append(BlockRGAResult(
            name=b.name,
            model=str(b.model),
            repair_dist=_repair_dist_str(b.repair_dist) if b.repair_dist else "—",
            metrics=RGAMetrics(
                lambda_=b.model.lambda_,
                beta=b.model.beta,
                trend=b.model.trend,
                mttf_at_t=b.model.mttf_at(t_op),
                intensity_at_t=b.model.intensity(t_op),
                expected_failures=b.model.expected_failures(t_op),
                mttr=b.mttr,
                mttr_dist=_repair_dist_str(b.repair_dist) if b.repair_dist else "—",
                availability=b.availability,
                birnbaum_importance=ib,
                criticality_importance=ci,
            ),
        ))
    rga_results.sort(key=lambda b: b.metrics.criticality_importance, reverse=True)

    return CalcResponse(
        system=system_name, t=t,
        availability=A_sys,
        blocks_r=rga_results,
        metrics=SystemMetrics(
            metric_type="availability", value=A_sys, availability=A_sys,
        ),
    )


def _collect_nodes(node, nr_list, r_list):
    if isinstance(node, BlockNode):
        nr_list.append(node)
    elif isinstance(node, RepairableBlockNode):
        r_list.append(node)
    elif isinstance(node, GateNode):
        for child in node.children:
            _collect_nodes(child, nr_list, r_list)


def _block_parent_map(node: GateNode, parent: GateNode | None = None) -> dict:
    """Mapeia nome do bloco → gate pai."""
    result = {}
    for child in node.children:
        if isinstance(child, BlockNode):
            result[child.name] = parent or node
        elif isinstance(child, GateNode):
            result.update(_block_parent_map(child, child))
    return result


# ─────────────────────────────────────────────────────────────────────────────
# ALOCAÇÃO OTIMIZADA
# ─────────────────────────────────────────────────────────────────────────────

def _cost(R_i: float, R_min: float, R_max: float, f: float) -> float:
    denom = R_max - R_i
    if denom <= 1e-9:
        return float("inf")
    return float(np.exp((1.0 - f) * (R_i - R_min) / denom))


def optimize_allocation(
    system_name: str, raw: dict, t: float, R_target: float,
) -> "OptimizeResponse":
    from rbd.models import BlockAllocationResult, OptimizeResponse

    root = build_tree(raw)
    all_blocks: list[BlockNode] = []
    _collect_nodes(root, all_blocks, [])

    if root._dominant_type() != "nr":
        raise ValueError("Alocação otimizada só disponível para sistemas não reparáveis.")

    n            = len(all_blocks)
    R_mins       = [b.R(t) for b in all_blocks]
    R_maxs       = [b.r_max for b in all_blocks]
    feasibilities= [b.feasibility for b in all_blocks]

    def total_cost(Rs):
        return sum(_cost(Rs[i], R_mins[i], R_maxs[i], feasibilities[i]) for i in range(n))

    def sys_reliability(Rs):
        try:
            for i, b in enumerate(all_blocks):
                b._override_r = float(Rs[i])
            return root.R(t)
        finally:
            for b in all_blocks:
                b._override_r = None

    bounds = [(R_mins[i], max(R_mins[i], min(R_maxs[i] - 1e-6, 0.999999))) for i in range(n)]
    x0     = np.array([b[0] for b in bounds])

    res = minimize(
        total_cost, x0, method="SLSQP",
        bounds=bounds,
        constraints=[{"type": "ineq", "fun": lambda Rs: sys_reliability(Rs) - R_target}],
        options={"ftol": 1e-9, "maxiter": 1000},
    )

    R_achieved = sys_reliability(res.x)
    ibs        = [_birnbaum(root, b, t) for b in all_blocks]

    block_results = [
        BlockAllocationResult(
            name=all_blocks[i].name,
            R_current=R_mins[i],
            R_target=float(res.x[i]),
            delta_R=float(res.x[i]) - R_mins[i],
            feasibility=feasibilities[i],
            cost=_cost(float(res.x[i]), R_mins[i], R_maxs[i], feasibilities[i]),
            ib=ibs[i],
        )
        for i in range(n)
    ]
    block_results.sort(key=lambda b: b.delta_R, reverse=True)

    return OptimizeResponse(
        system=system_name, t=t,
        R_current=sys_reliability(np.array(R_mins)),
        R_target=R_target, R_achieved=R_achieved,
        total_cost=float(res.fun),
        blocks=block_results,
        feasible=R_achieved >= R_target - 1e-4,
    )


# ─────────────────────────────────────────────────────────────────────────────
# CURVA DE IMPORTÂNCIA DINÂMICA
# ─────────────────────────────────────────────────────────────────────────────

def importance_curve(
    system_name: str, raw: dict, n_points: int = 50,
) -> "ImportanceCurveResponse":
    from rbd.models import BlockImportanceCurve, ImportanceCurveResponse, ImportancePoint

    root = build_tree(raw)
    all_blocks: list[BlockNode] = []
    _collect_nodes(root, all_blocks, [])

    if root._dominant_type() != "nr":
        raise ValueError("Curva de importância só disponível para sistemas não reparáveis.")

    mttfs = [_mttf(lambda t_, _b=b: _b.dist.R(t_)) for b in all_blocks]
    t_max = min(max(m * 2.0 for m in mttfs), 1e7)
    t_values = np.linspace(t_max / n_points, t_max, n_points).tolist()

    curves = []
    for b in all_blocks:
        points = []
        for t in t_values:
            R_sys = root.R(t)
            F_sys = 1.0 - R_sys
            ib    = _birnbaum(root, b, t)
            F_i   = 1.0 - b.R(t)
            ci    = (ib * F_i / F_sys) if F_sys > 1e-9 else 0.0
            points.append(ImportancePoint(t=t, ib=ib, ci=ci))
        curves.append(BlockImportanceCurve(name=b.name, dist=str(b.dist), points=points))

    return ImportanceCurveResponse(system=system_name, n_points=n_points, blocks=curves)
