"""
engine.py — Fitting, R(t), Crow-AMSAA, koon otimizado e propagação pelo grafo
"""
from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq, minimize

from rbd.ad_bootstrap import diagnose
from rbd.confidence import attach
from rbd.models import (
    ImportancePair, AICcEntry, ARINCAllocationResult, ARINCICBlockResult,
    ARINCICResponse, ARINCResponse, BlockAllocationResult,
    BlockCalcResult, BlockImportanceCurve, BlockMetrics,
    BlockRGAResult, BlockSummary, CalcResponse, CrowAMSAA,
    Distribution, FailureModeCalcResult, FailureModeSummary,
    GateSummary, ImportanceCurveResponse, ImportancePoint,
    OptimizeResponse, RGAMetrics, RepairDistribution,
    SummaryResponse, SystemMetrics, infer_block_model_type,
    infer_failure_process, infer_repair_process,
)

warnings.filterwarnings("ignore", category=RuntimeWarning)

# ─────────────────────────────────────────────────────────────────────────────
# FITTING — não reparável
# ─────────────────────────────────────────────────────────────────────────────

LIFETIME_FIT_METHOD = "MLE"


def fit_best(ttf: list[float], suspended: list[float] | None = None,
             selected_distribution: str | None = None) -> tuple[Distribution, list[AICcEntry], bool]:
    from reliability.Fitters import (
        Fit_Weibull_2P, Fit_Normal_2P, Fit_Lognormal_2P,
    )
    from reliability.Probability_plotting import plotting_positions
    from reliability.Utils import anderson_darling

    if not ttf:
        raise RuntimeError("Nenhum TTF fornecido para ajuste.")

    kw = dict(
        failures=ttf,
        right_censored=suspended if suspended else None,
        show_probability_plot=False,
        print_results=False,
        method=LIFETIME_FIT_METHOD,
    )
    candidates: list[tuple[float, Distribution, float, bool]] = []

    for cls, build in [
        (Fit_Weibull_2P,     lambda r: Distribution("weibull",     {"beta": r.beta,  "eta": r.alpha},  float(r.AICc))),
        (Fit_Normal_2P,      lambda r: Distribution("normal",      {"mu": r.mu, "sigma": r.sigma},      float(r.AICc))),
        (Fit_Lognormal_2P,   lambda r: Distribution("lognormal",   {"mu_ln": r.mu, "sigma_ln": r.sigma},float(r.AICc))),
    ]:
        try:
            r = cls(**kw)
            fitted = build(r)
            fitted._mle = "MLE" in r.method
            if math.isfinite(fitted.aicc) and all(math.isfinite(v) for v in fitted.params.values()):
                candidates.append((float(r.AICc), fitted, float(r.AD), "MLE" in r.method))
        except Exception:
            pass

    # The one-parameter exponential has a closed-form MLE. Using it
    # avoids the numerical optimizer's scale-dependent stopping error.
    observations = list(ttf) + list(suspended or [])
    n = len(observations)
    if n > 2 and all(math.isfinite(t) and t > 0 for t in observations):
        rate = len(ttf) / math.fsum(observations)
        ll = len(ttf) * math.log(rate) - rate * math.fsum(observations)
        dist = Distribution("exponential", {"lambda_": rate}, 2 - 2 * ll + 4 / (n - 2))
        dist._mle = True
        x, y = plotting_positions(failures=ttf, right_censored=suspended or None)
        ad = float(anderson_darling(-np.expm1(-rate * np.asarray(x)), y))
        candidates.append((dist.aicc, dist, ad, True))

    if not candidates:
        raise RuntimeError("Nenhuma distribuição convergiu para os TTFs fornecidos.")

    ranked = sorted(candidates, key=lambda x: x[0])
    if selected_distribution is not None:
        selected = next((row for row in ranked if row[1].dist_type == selected_distribution), None)
        if selected is None:
            raise ValueError(f"A distribuição manual '{selected_distribution}' não está disponível para estes dados. "
                             "Revise o ajuste ou volte à seleção automática.")
    else:
        selected = ranked[0]
    _, best_dist, _, _ = selected
    aicc_table = [
        AICcEntry(
            dist_type=d.dist_type, aicc=d.aicc, ad=ad, params=d.params,
            fit_method="MLE" if mle else "Outro (fallback)",
            **diagnose(d.dist_type, ad, ttf, suspended, mle),
            selected=(d.dist_type == best_dist.dist_type),
        )
        for _, d, ad, mle in ranked
    ]
    return best_dist, aicc_table, next(row.ad_warn for row in aicc_table if row.selected)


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
            candidates.append((float(aicc), dist_type, params))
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
    return str(Distribution(rd.dist_type, rd.params, rd.aicc))


# ─────────────────────────────────────────────────────────────────────────────
# FITTING — Crow-AMSAA
# ─────────────────────────────────────────────────────────────────────────────

def fit_crow_amsaa(times_between_failures: list[float], exposure: float | None = None) -> CrowAMSAA:
    tbf = list(times_between_failures)
    n   = len(tbf)
    if n < 2:
        raise ValueError("Crow-AMSAA requer ao menos 2 tempos entre falhas.")

    if not all(math.isfinite(x) and x > 0 for x in tbf):
        raise ValueError("TBF deve ser positivo e finito.")
    T   = np.cumsum(tbf)
    T_n = float(T[-1]) if exposure is None else exposure
    if exposure is not None and math.isclose(T_n, float(T[-1]), rel_tol=1e-12):
        T[-1] = T_n
    if not math.isfinite(T_n) or T_n < float(T[-1]):
        raise ValueError("A exposição deve alcançar pelo menos a última falha.")

    try:
        sum_ln = float(np.sum(np.log(T_n / T)))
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

def _mttf(R_func: Callable[[float], float]) -> float:
    t_max = 1.0
    for _ in range(60):
        if R_func(t_max) < 1e-6:
            break
        t_max *= 2.0
    return float(quad(R_func, 0.0, t_max, epsabs=1e-8, epsrel=1e-8)[0])


def _bx_life(R_func: Callable[[float], float], bx: float) -> float:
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


def _hazard(R_func: Callable[[float], float], t: float, dt: float = 1e-3) -> float:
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


def _birnbaum_avail(
    root: "GateNode", block: "RepairableBlockNode", t: float | None = None, delta: float = 1e-4,
) -> float:
    a_i  = block.availability
    a_hi = min(a_i + delta, 1.0)
    a_lo = max(a_i - delta, 0.0)
    if a_hi == a_lo:
        return 0.0
    try:
        block._override_a = a_hi
        sys_hi = root.A(t)
        block._override_a = a_lo
        sys_lo = root.A(t)
    finally:
        block._override_a = None
    return (sys_hi - sys_lo) / (a_hi - a_lo)


# ─────────────────────────────────────────────────────────────────────────────
# k-out-of-n — binomial (idênticos) + Poisson-binomial DP (não-idênticos)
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


def _koon_poisson_binomial(rs: list[float], k: int) -> float:
    """
    Probabilidade de ao menos k sucessos com componentes independentes
    não necessariamente idênticos.

    Calcula a distribuição Poisson-binomial por programação dinâmica:
    dp[j] = P(exatamente j sucessos após processar os componentes vistos).
    Complexidade O(n²), substituindo a enumeração anterior O(2^n).
    """
    n = len(rs)
    dp = [0.0] * (n + 1)
    dp[0] = 1.0

    for i, r in enumerate(rs, start=1):
        q = 1.0 - r
        for j in range(i, 0, -1):
            dp[j] = dp[j] * q + dp[j - 1] * r
        dp[0] *= q

    return float(sum(dp[k:]))


def _event_space(rs: list[float], k: int) -> float:
    """
    k-out-of-n para componentes independentes.

    - Componentes idênticos     → fórmula binomial O(n)
    - Componentes não idênticos → Poisson-binomial por DP O(n²)
    """
    n = len(rs)
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if n == 0:
        return 0.0
    if k == 1:
        result = 1.0
        for r in rs:
            result *= (1.0 - r)
        return 1.0 - result
    if k == n:
        result = 1.0
        for r in rs:
            result *= r
        return result

    if _all_identical(rs):
        return _koon_binomial(rs[0], k, n)

    return _koon_poisson_binomial(rs, k)


# ─────────────────────────────────────────────────────────────────────────────
# NÓS DA ÁRVORE
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class FailureModeNode:
    """Modo de falha de um bloco — tem distribuição própria ajustada por AICc."""
    name:         str
    ttf:          list[float]
    suspended:    list[float]       = field(default_factory=list)
    prior_params: dict | None       = None   # prior Bayesiano persistido
    dist:         Distribution | None = None
    aicc_table:   list[AICcEntry]     = field(default_factory=list)
    ad_warn:      bool                = False
    new_prior:    dict | None         = None  # posterior após fit — para salvar
    selected_distribution: str | None = None

    def fit(self, suspended_auto: list[float] | None = None):
        """
        Ajusta a distribuição combinando:
        - suspended_auto: TTFs dos modos irmãos (gerados automaticamente)
        - self.suspended: right-censored externos explícitos

        Se prior_params existir, usa atualização Bayesiana sequencial.
        Caso contrário, usa MLE puro e inicializa o prior.

        Likelihood = ∏ f(t_i) × ∏ R(s_j)
        """
        all_suspended = (suspended_auto or []) + self.suspended

        self.new_prior = None
        if self.prior_params and self.selected_distribution is None:
            # Atualização Bayesiana sequencial
            try:
                dist, new_prior = fit_bayesian_update(
                    self.prior_params,
                    self.ttf,
                    new_suspended=all_suspended if all_suspended else None,
                )
                self.dist      = dist
                self.new_prior = new_prior
                self.ad_warn   = False
                self.aicc_table = []
                return
            except Exception as e:
                # Fallback para MLE apenas se tiver dados suficientes
                if len(self.ttf) < 2:
                    raise RuntimeError(
                        f"Modo '{self.name}': atualização Bayesiana falhou e dataset "
                        f"insuficiente para MLE ({len(self.ttf)} TTF). Erro: {e}"
                    )

        # MLE puro (primeira vez ou fallback com dados suficientes)
        if len(self.ttf) < 2:
            raise RuntimeError(
                f"Modo '{self.name}': mínimo 2 TTFs para ajuste MLE. "
                "Use mode-append para adicionar mais dados."
            )
        self.dist, self.aicc_table, self.ad_warn = fit_best(
            self.ttf,
            suspended=all_suspended if all_suspended else None,
            selected_distribution=self.selected_distribution,
        )
        # A escolha manual usa MLE, sem criar posterior sequencial.
        if self.selected_distribution is None:
            self.new_prior = _init_prior_from_mle(self.dist, self.ttf, all_suspended)

    def R(self, t: float) -> float:
        if self.dist is None:
            raise RuntimeError(f"Modo '{self.name}' não foi ajustado.")
        return self.dist.R(t)


@dataclass
class BlockNode:
    name:          str
    ttf:           list[float]
    model_type:    str                       = "non_repairable"
    failure_process: str                     = "fitted_lifetime"
    repair_process:  str                     = "none"
    suspended:     list[float]               = field(default_factory=list)
    dist:          Distribution | None       = None
    aicc_table:    list[AICcEntry]           = field(default_factory=list)
    ad_warn:       bool                      = False
    feasibility:   float                     = 0.5
    r_max:         float                     = 1.0
    custo_pmm:     float | None              = None
    corrective_cost: float | None = None
    codigo_bom:    str | None                = None
    repair_policy: str                       = "perfect_repair"
    repair_effectiveness_q: float            = 0.0
    failure_modes: list[FailureModeNode]     = field(default_factory=list)
    _override_r:   float | None              = field(default=None, repr=False)
    selected_distribution: str | None       = None

    def fit(self):
        if self.failure_modes:
            if self.ttf:
                import warnings as _w
                _w.warn(f"Bloco '{self.name}' tem TTF e modos de falha — TTF ignorado, usando modos de falha.")

            # Modos competitivos:
            # Suspensões de cada modo = TTFs dos modos irmãos (automático) + suspended externos
            for fm in self.failure_modes:
                suspended_auto = [
                    t for other in self.failure_modes
                    if other.name != fm.name
                    for t in other.ttf
                ]
                fm.fit(suspended_auto=suspended_auto)

            best_mode = min(self.failure_modes, key=lambda m: m.dist.aicc)
            self.dist       = best_mode.dist
            self.aicc_table = best_mode.aicc_table
            self.ad_warn    = any(m.ad_warn for m in self.failure_modes)
        elif self.ttf:
            # Bloco simples: usa TTFs como falhas + suspended como right-censored
            self.dist, self.aicc_table, self.ad_warn = fit_best(
                self.ttf,
                suspended=self.suspended if self.suspended else None,
                selected_distribution=self.selected_distribution,
            )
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

    def A(self, t: float | None = None) -> float:
        """Disponibilidade de bloco sem reparo: probabilidade de ainda estar operante em t."""
        if t is None:
            raise ValueError("O tempo t é obrigatório para disponibilidade de bloco não reparável.")
        return self.R(t)


@dataclass
class RepairableBlockNode:
    name:         str
    ttf:          list[float]
    repair_times: list[float]
    model_type:   str = "repairable_crow"
    failure_process: str = "crow_amsaa"
    repair_process:  str = "fitted_ttr"
    repair_policy: str = "perfect_repair"
    repair_effectiveness_q: float = 0.0
    model:        CrowAMSAA | None = None
    repair_dist:  RepairDistribution | None = None
    observation_end: float | None = None
    crow_scenario: str = "operational"
    custo_pmm: float | None = None
    corrective_cost: float | None = None

    @property
    def frozen(self):
        return self.crow_scenario == "rga_frozen"

    @property
    def exposure(self):
        return self.observation_end or sum(self.ttf)

    _override_a:  float | None = field(default=None, repr=False)

    def fit(self):
        self.model       = fit_crow_amsaa(self.ttf, self.observation_end)
        self.repair_process = infer_repair_process(model_type=self.model_type, repair_times=self.repair_times)
        self.repair_dist = fit_repair(self.repair_times) if len(self.repair_times) >= 2 else None

    @property
    def mttr(self) -> float | None:
        """MTTR da distribuição ajustada (média analítica)."""
        if self.repair_dist is not None:
            return self.repair_dist.mean
        return float(np.mean(self.repair_times)) if self.repair_times else None

    @property
    def mttf_current(self) -> float:
        return self.model.mttf_at(self.exposure)

    @property
    def availability(self) -> float | None:
        if self._override_a is not None:
            return self._override_a
        mttf = self.mttf_current
        mttr = self.mttr
        return mttf / (mttf + mttr) if mttr is not None else None

    def A(self) -> float:
        if self.availability is None:
            raise ValueError(f"{self.name}: informe MTTR ou TTR para calcular disponibilidade.")
        return self.availability

    def R(self, t: float) -> float:
        """Confiabilidade de missão condicional: probabilidade de zero falhas nos próximos t."""
        if t <= 0:
            return 1.0
        if self.frozen:
            return math.exp(-self.model.intensity(self.exposure)*t)
        current_age = self.exposure
        expected_now = self.model.expected_failures(current_age)
        expected_end = self.model.expected_failures(current_age + t)
        return math.exp(-max(expected_end - expected_now, 0.0))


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

    def A(self, t: float | None = None) -> float:
        avs = [c.A(t) if isinstance(c, (BlockNode, GateNode)) else c.A() for c in self.children]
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

def _build_tree(raw: dict) -> GateNode:
    gates_raw = raw["gates"]

    def _block_model_type(child: dict) -> str:
        return infer_block_model_type(
            model_type=child.get("model_type"),
            repairable=bool(child.get("repairable")),
            repair_times=child.get("repair_times") or [],
            failure_modes=child.get("failure_modes") or [],
        )

    cache: dict[str, GateNode] = {}

    def resolve_gate(name: str) -> GateNode:
        if name in cache:
            return cache[name]
        g_raw = gates_raw[name]
        node  = GateNode(name=name, gate_type=g_raw["type"], k=g_raw.get("k") or 1)
        cache[name] = node
        for child in g_raw.get("children", []):
            if child["kind"] == "block":
                model_type = _block_model_type(child)
                if model_type == "repairable_crow":
                    b = RepairableBlockNode(
                        name=child["name"],
                        ttf=child["ttf"],
                        repair_times=child.get("repair_times") or [],
                        model_type=model_type,
                        failure_process=child.get("failure_process") or "crow_amsaa",
                        crow_scenario=child.get("crow_scenario") or "operational",
                        observation_end=child.get("observation_end"),
                        repair_process=child.get("repair_process") or "fitted_ttr",
                        repair_policy=child.get("repair_policy") or "perfect_repair",
                        repair_effectiveness_q=float(child.get("repair_effectiveness_q") or 0.0),
                        custo_pmm=child.get("custo_pmm"),
                        corrective_cost=child.get("corrective_cost"),
                    )
                else:
                    failure_modes = [
                        FailureModeNode(
                            name=fm["name"],
                            ttf=fm["ttf"],
                            suspended=fm.get("suspended") or [],
                            prior_params=fm.get("prior_params"),
                            selected_distribution=fm.get("selected_distribution"),
                        )
                        for fm in child.get("failure_modes") or []
                    ]
                    b = BlockNode(
                        name=child["name"],
                        model_type=model_type,
                        failure_process=child.get("failure_process") or infer_failure_process(
                            model_type=model_type,
                            failure_modes=failure_modes,
                        ),
                        repair_process=child.get("repair_process") or infer_repair_process(
                            model_type=model_type,
                            repairable=False,
                            repair_times=child.get("repair_times") or [],
                        ),
                        ttf=child["ttf"],
                        suspended=child.get("suspended") or [],
                        feasibility=float(child.get("feasibility") or 0.5),
                        r_max=float(child.get("r_max") or 1.0),
                        custo_pmm=child.get("custo_pmm"),
                        corrective_cost=child.get("corrective_cost"),
                        codigo_bom=child.get("codigo_bom"),
                        repair_policy=child.get("repair_policy") or "perfect_repair",
                        repair_effectiveness_q=float(child.get("repair_effectiveness_q") or 0.0),
                        failure_modes=failure_modes,
                        selected_distribution=child.get("selected_distribution"),
                    )
                b.fit()
                node.children.append(b)
            elif child["kind"] == "gate":
                node.children.append(resolve_gate(child["name"]))
        return node

    return resolve_gate(raw["root_gate"]["name"])


def build_tree(raw: dict) -> GateNode:
    """Constrói a árvore para análise e simulação RAM."""
    return _build_tree(raw)


# Nomes públicos mantidos por compatibilidade com consumidores existentes.
build_tree_analytic = build_tree
build_tree_ram = build_tree


# ─────────────────────────────────────────────────────────────────────────────
# CÁLCULO PRINCIPAL
# ─────────────────────────────────────────────────────────────────────────────

def calc(
    system_name: str,
    raw:         dict,
    t:           float,
    bx:          float = 10.0,
    curve_ts:    list[float] | None = None,
    *, method="fisher", level=.95, side="both", exposures=None,
) -> CalcResponse:

    root     = build_tree_analytic(raw)
    all_nr: list[BlockNode]           = []
    all_r:  list[RepairableBlockNode] = []
    _collect_nodes(root, all_nr, all_r)

    if exposures:
        if set(exposures) - {b.name for b in all_r}:
            raise ValueError("Exposição permitida apenas para blocos Crow-AMSAA presentes.")
        for b in all_r:
            if b.name in exposures:
                b.observation_end = exposures[b.name]
                b.model = fit_crow_amsaa(b.ttf, b.exposure)

    def life_curve(horizon: float, reliability: Callable[[float], float],
                   hazard: Callable[[float], float]) -> list[tuple[float, float, float | None]]:
        """Pontos do modelo ajustado; risco infinito no instante zero é omitido."""
        points = []
        for index in range(81):
            time = horizon * index / 80
            rate = hazard(time)
            points.append((
                time,
                max(0.0, min(1.0, reliability(time))),
                rate if math.isfinite(rate) and rate >= 0 else None,
            ))
        return points

    # Same basis for every leaf within a ranking. For an independent
    # tree, Birnbaum is the exact difference between forcing up and down.
    def importance(leaf, availability, system_probability):
        def conditional(node, forced):
            if node is leaf:
                return forced
            if isinstance(node, GateNode):
                return node._combine([conditional(child, forced) for child in node.children])
            if availability and isinstance(node, RepairableBlockNode):
                return node.availability
            return node.R(t)

        ib = conditional(root, 1.) - conditional(root, 0.)
        value = leaf.availability if availability and isinstance(leaf, RepairableBlockNode) else leaf.R(t)
        ci = ib * (1 - value) / (1 - system_probability) if system_probability < 1 else 0.
        return ImportancePair(birnbaum=ib, criticality=ci)

    R_sys = root.R(t)
    A_sys = root.A(t) if all_r and all(b.mttr is not None for b in all_r) else None

    def indices(leaf):
        rel = importance(leaf, False, R_sys)
        avail = importance(leaf, True, A_sys) if A_sys is not None else None
        primary = avail or rel
        return dict(reliability_importance=rel, availability_importance=avail,
                    birnbaum_importance=primary.birnbaum, criticality_importance=primary.criticality)

    def non_repairable_results() -> list[BlockCalcResult]:
        parent_map = _block_parent_map(root)
        results = []
        for b in all_nr:
            def R_b(t_, _b=b):
                return _b.R(t_)
            gate_parent = parent_map.get(b.name)
            R_equip = gate_parent.R(t) if gate_parent else R_sys
            observations = [*b.ttf, *b.suspended]
            for mode in b.failure_modes:
                observations.extend(mode.ttf)
                observations.extend(mode.suspended)
            horizon = max(2 * t, 1.25 * max(observations, default=0.0), 1.0)

            def block_hazard(time: float, block: BlockNode = b) -> float:
                if block.failure_modes:
                    return sum(mode.dist.hazard(time) for mode in block.failure_modes)
                return block.dist.hazard(time)

            fm_results = [
                FailureModeCalcResult(
                    name=fm.name, dist=str(fm.dist), fit_method=LIFETIME_FIT_METHOD,
                    R_t=fm.R(t), aicc_table=fm.aicc_table, ad_warn=fm.ad_warn,
                )
                for fm in b.failure_modes
            ]
            results.append(BlockCalcResult(
                name=b.name,
                model_type=b.model_type,
                failure_process=b.failure_process,
                repair_process=b.repair_process,
                dist=str(b.dist) if not b.failure_modes else f"Competing Failures ({len(b.failure_modes)} modos)",
                fit_method=LIFETIME_FIT_METHOD,
                R_t=b.R(t),
                aicc_table=b.aicc_table,
                ad_warn=b.ad_warn,
                life_curve=life_curve(horizon, R_b, block_hazard),
                metrics=BlockMetrics(
                    mttf=_mttf(R_b), bx_life=_bx_life(R_b, bx), bx=bx,
                    hazard_t=_hazard(R_b, t), **indices(b),
                    R_equipamento=R_equip,
                    R_sistema=R_sys, custo_pmm=b.custo_pmm,
                    custo_falha_esperado=(1.0 - b.R(t)) * b.custo_pmm if b.custo_pmm else None,
                ),
                failure_modes=fm_results,
            ))
        return sorted(results, key=lambda item: item.metrics.criticality_importance, reverse=True)

    def repairable_results() -> list[BlockRGAResult]:
        results = []
        for b in all_r:
            t_op = b.exposure
            horizon = max(2 * t, 1.25 * t_op, 1.0)
            results.append(BlockRGAResult(
                R_t=b.R(t), name=b.name, model_type=b.model_type,
                failure_process=b.failure_process, repair_process=b.repair_process,
                model=str(b.model),
                repair_dist=_repair_dist_str(b.repair_dist) if b.repair_dist else "—",
                life_curve=life_curve(
                    horizon, b.R,
                    lambda time, block=b, age=t_op: block.model.intensity(age if block.frozen else age + time),
                ),
                metrics=RGAMetrics(
                    lambda_=b.model.lambda_, beta=b.model.beta, trend=b.model.trend,
                    mttf_at_t=b.model.mttf_at(t_op), intensity_at_t=b.model.intensity(t_op),
                    expected_failures=b.model.expected_failures(t_op), mttr=b.mttr,
                    mttr_dist=_repair_dist_str(b.repair_dist) if b.repair_dist else "—",
                    availability=b.availability, **indices(b),
                ),
            ))
        return sorted(results, key=lambda item: item.metrics.criticality_importance, reverse=True)

    # ── Sistema não reparável ─────────────────────────────────────────────
    if not all_r:
        F_sys = 1.0 - R_sys
        block_results = non_repairable_results()

        def R_sys_func(t_):
            return root.R(t_)
        curve = [(ct, root.R(ct)) for ct in curve_ts] if curve_ts else None

        response = CalcResponse(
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
        attach(response, root, all_nr + all_r, method, level, side)
        response._prior_updates = _collect_prior_updates(all_nr)
        return response

    # Mixed and repairable systems expose both outcomes. The availability
    # proxy freezes Crow intensity at the observed age, not at mission end.
    response = CalcResponse(
        system=system_name, t=t, R=R_sys, F=1-R_sys, availability=A_sys,
        blocks_nr=non_repairable_results(), blocks_r=repairable_results(),
        metrics=SystemMetrics(metric_type="availability", value=A_sys, availability=A_sys,
                              availability_method="current_intensity_proxy") if A_sys is not None else
                SystemMetrics(metric_type="reliability", value=R_sys),
        curve=[(ct, root.R(ct)) for ct in curve_ts] if curve_ts else None,
    )
    attach(response, root, all_nr + all_r, method, level, side)
    response._prior_updates = _collect_prior_updates(all_nr)
    return response


def _collect_prior_updates(blocks: list[BlockNode]) -> list[dict]:
    updates = []
    for block in blocks:
        for fm in block.failure_modes:
            if fm.new_prior:
                updates.append({
                    "block": block.name,
                    "mode": fm.name,
                    "prior": fm.new_prior,
                })
    return updates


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

def _cost(R_i: float, R_min: float, R_max: float, f: float,
          custo_pmm: float | None = None, custo_ref: float = 1.0) -> float:
    """
    Função de custo ReliaSoft ponderada pelo custo financeiro do componente.

    C(R_i) = exp((1-f) × (R_i - R_min) / (R_max - R_i)) × (custo_pmm / custo_ref)

    Sem custo_pmm: todos os blocos têm mesmo peso financeiro (comportamento original).
    Com custo_pmm: blocos mais caros recebem maior peso — o otimizador prefere
    melhorar componentes baratos quando o ganho de R_sys é equivalente.
    """
    denom = R_max - R_i
    if denom <= 1e-9:
        # Bloco já em R_max — sem margem de melhoria, custo zero
        return 0.0
    base = float(np.exp((1.0 - f) * (R_i - R_min) / denom))
    if custo_pmm is not None and custo_ref > 0:
        return base * (custo_pmm / custo_ref)
    return base


def _log_cost(R_i: float, R_min: float, R_max: float, f: float,
              custo_pmm: float | None = None, custo_ref: float = 1.0) -> float:
    """Log de ``_cost`` para evitar overflow e gradientes exponenciais no SLSQP."""
    denom = R_max - R_i
    if denom <= 1e-9:
        return -math.inf
    value = (1.0 - f) * (R_i - R_min) / denom
    if custo_pmm is not None and custo_ref > 0:
        weight = custo_pmm / custo_ref
        if weight > 0:
            value += math.log(weight)
    return float(value)


def optimize_allocation(
    system_name: str, raw: dict, t: float, R_target: float,
) -> OptimizeResponse:
    """
    Alocação otimizada da confiabilidade via SLSQP.

    Minimiza Σ C_i(R_i) sujeito a R_sys(R_1,...,R_n) ≥ R_target.

    Blocos com R_atual ≥ R_max (sem margem de melhoria) são excluídos
    da otimização e mantidos fixos em R_atual — evita bounds degenerados
    e garante serialização JSON válida no output.
    """

    root = build_tree_analytic(raw)
    all_blocks: list[BlockNode] = []
    repairable_blocks: list[RepairableBlockNode] = []
    _collect_nodes(root, all_blocks, repairable_blocks)

    if repairable_blocks:
        raise ValueError("Alocação otimizada só disponível para sistemas não reparáveis.")

    n             = len(all_blocks)
    R_mins        = [b.R(t) for b in all_blocks]
    R_maxs        = [b.r_max for b in all_blocks]
    feasibilities = [b.feasibility for b in all_blocks]
    custos_pmm    = [b.custo_pmm for b in all_blocks]
    custo_ref     = max((c for c in custos_pmm if c is not None), default=None)

    # Blocos ativos: têm margem real de melhoria (R_atual < R_max - ε)
    # Blocos inativos: já em R_max ou muito próximos — mantidos fixos
    active_idx   = [i for i in range(n) if R_mins[i] < R_maxs[i] - 1e-6]

    ibs = [_birnbaum(root, all_blocks[i], t) for i in range(n)]

    # Sistema já atinge a meta sem nenhuma intervenção
    R_current = R_mins[0]
    try:
        for i, b in enumerate(all_blocks):
            b._override_r = R_mins[i]
        R_current = root.R(t)
    finally:
        for b in all_blocks:
            b._override_r = None

    if R_current >= R_target or not active_idx:
        # Uma meta já atendida não exige investimento; componentes sem margem
        # nunca podem produzir uma solução falsamente factível.
        block_results = [
            BlockAllocationResult(
                name=all_blocks[i].name,
                R_current=R_mins[i],
                R_target=R_mins[i],
                delta_R=0.0,
                feasibility=feasibilities[i],
                cost=0.0,
                ib=ibs[i],
            )
            for i in range(n)
        ]
        return OptimizeResponse(
            system=system_name, t=t,
            R_current=R_current,
            R_target=R_target, R_achieved=R_current,
            total_cost=0.0,
            blocks=block_results,
            feasible=R_current >= R_target,
        )

    # Vetores apenas dos blocos ativos — SLSQP opera só neles
    R_mins_a  = [R_mins[i]        for i in active_idx]
    R_maxs_a  = [R_maxs[i]        for i in active_idx]
    feas_a    = [feasibilities[i]  for i in active_idx]
    custos_a  = [custos_pmm[i]     for i in active_idx]

    def _Rs_full(Rs_active: np.ndarray) -> list[float]:
        """Reconstrói vetor completo: ativos otimizados + inativos fixos."""
        Rs = list(R_mins)
        for j, i in enumerate(active_idx):
            Rs[i] = float(Rs_active[j])
        return Rs

    def sys_reliability(Rs_active: np.ndarray) -> float:
        Rs = _Rs_full(Rs_active)
        try:
            for i, b in enumerate(all_blocks):
                b._override_r = Rs[i]
            return root.R(t)
        finally:
            for b in all_blocks:
                b._override_r = None

    bounds = [
        (R_mins_a[j], min(R_maxs_a[j] - 1e-6, 0.999999))
        for j in range(len(active_idx))
    ]

    def log_cost_and_gradient(Rs_active: np.ndarray) -> tuple[float, np.ndarray]:
        logs = np.array([
            _log_cost(float(Rs_active[j]), R_mins_a[j], R_maxs_a[j], feas_a[j],
                      custos_a[j], custo_ref)
            for j in range(len(active_idx))
        ])
        largest = float(max(logs))
        weights = np.exp(logs - largest)
        weight_sum = float(np.sum(weights))
        # Derivative of log(C_i). The log-sum-exp gradient is the
        # cost-weighted derivative, avoiding overflow at high targets.
        slopes = ((1.0 - np.asarray(feas_a)) *
                  (np.asarray(R_maxs_a) - np.asarray(R_mins_a)) /
                  (np.asarray(R_maxs_a) - Rs_active) ** 2)
        return largest + math.log(weight_sum), weights / weight_sum * slopes

    def sys_gradient(Rs_active: np.ndarray) -> np.ndarray:
        # An independent RBD tree is multilinear in each component's R.
        # Evaluate the exact Birnbaum derivative at the candidate, not a
        # finite difference around the original reliability.
        gradient = np.empty_like(Rs_active)
        for j in range(len(Rs_active)):
            probe = Rs_active.copy()
            probe[j] = 1.0
            high = sys_reliability(probe)
            probe[j] = 0.0
            low = sys_reliability(probe)
            gradient[j] = high - low
        return gradient

    lower = np.array([bound[0] for bound in bounds])
    upper = np.array([bound[1] for bound in bounds])
    R_max_system = sys_reliability(upper)
    if R_max_system < R_target:
        raise ValueError(
            f"Meta R={R_target:.6f} não atingível: máximo configurado do sistema "
            f"é R={R_max_system:.6f}. Revise R_max ou a meta."
        )

    def feasible_boundary(start: np.ndarray) -> np.ndarray:
        """Find the first feasible point toward the feasible upper bounds."""
        if sys_reliability(start) >= R_target:
            return start.copy()
        lo, hi = 0.0, 1.0
        feasible = upper.copy()
        for _ in range(80):
            mid = (lo + hi) / 2.0
            candidate = start + mid * (upper - start)
            if sys_reliability(candidate) >= R_target:
                hi, feasible = mid, candidate
            else:
                lo = mid
        return feasible

    x0 = feasible_boundary(lower)
    log_initial, initial_gradient = log_cost_and_gradient(x0)
    # Constant positive scaling preserves the optimizer's minimizer and
    # improves the relative conditioning of objective and constraint.
    # Scale ftol by the same constant: the original 1e-9 objective
    # tolerance is not relaxed. Keep the constraint in reliability units.
    scales = [max(1.0, abs(log_initial)), max(1.0, float(np.max(np.abs(initial_gradient))))]
    candidates = []
    for scale in dict.fromkeys(scales):
        res = minimize(
            lambda Rs: log_cost_and_gradient(Rs)[0] / scale, x0, method="SLSQP",
            jac=lambda Rs: log_cost_and_gradient(Rs)[1] / scale,
            bounds=bounds,
            constraints=[{"type": "ineq", "fun": lambda Rs: sys_reliability(Rs) - R_target,
                          "jac": sys_gradient}],
            options={"ftol": 1e-9 / scale, "maxiter": 1000},
        )
        if not res.success or not np.all(np.isfinite(res.x)):
            continue
        solution = np.clip(res.x, lower, upper)
        # Do not accept an infeasible solver result as optimal. Only
        # polish a small residual within the old 1e-6 validation limit,
        # then require the actual recalculated R to meet the full target.
        if sys_reliability(solution) < R_target - 1e-6:
            continue
        solution = feasible_boundary(solution)
        if sys_reliability(solution) >= R_target:
            candidates.append(solution)
            break
    if not candidates:
        attained = sys_reliability(np.clip(res.x, lower, upper)) if np.all(np.isfinite(res.x)) else float("nan")
        raise RuntimeError(
            "O otimizador não convergiu para uma solução que satisfaça a meta "
            f"(atingido={attained:.6f}, meta={R_target:.6f}; {res.message})."
        )
    solution = candidates[0]
    R_achieved = sys_reliability(solution)

    # Monta resultado para todos os blocos
    # Ativos: valores otimizados; Inativos: fixos em R_atual com delta=0 e cost=0
    active_map = {i: j for j, i in enumerate(active_idx)}
    block_results = []
    for i in range(n):
        if i in active_map:
            j        = active_map[i]
            R_tgt    = float(solution[j])
            cost_val = _cost(R_tgt, R_mins_a[j], R_maxs_a[j], feas_a[j],
                             custos_a[j], custo_ref)
        else:
            R_tgt    = R_mins[i]
            cost_val = 0.0

        block_results.append(BlockAllocationResult(
            name=all_blocks[i].name,
            R_current=R_mins[i],
            R_target=R_tgt,
            delta_R=R_tgt - R_mins[i],
            feasibility=feasibilities[i],
            cost=cost_val,
            ib=ibs[i],
        ))

    block_results.sort(key=lambda b: b.delta_R, reverse=True)

    total_cost_value = sum(block.cost for block in block_results)
    return OptimizeResponse(
        system=system_name, t=t,
        R_current=R_current,
        R_target=R_target, R_achieved=R_achieved,
        total_cost=total_cost_value,
        blocks=block_results,
        feasible=R_achieved >= R_target,
    )


# ─────────────────────────────────────────────────────────────────────────────
# CURVA DE IMPORTÂNCIA DINÂMICA
# ─────────────────────────────────────────────────────────────────────────────

def importance_curve(
    system_name: str, raw: dict, n_points: int = 50,
) -> ImportanceCurveResponse:

    root = build_tree_analytic(raw)
    all_blocks: list[BlockNode] = []
    repairable_blocks: list[RepairableBlockNode] = []
    _collect_nodes(root, all_blocks, repairable_blocks)

    if repairable_blocks:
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


# ─────────────────────────────────────────────────────────────────────────────
# SUMMARY — visão hierárquica por equipamento
# ─────────────────────────────────────────────────────────────────────────────

def summary(system_name: str, raw: dict, t: float) -> SummaryResponse:

    root = build_tree_analytic(raw)
    summary_nr: list[BlockNode] = []
    summary_r: list[RepairableBlockNode] = []
    _collect_nodes(root, summary_nr, summary_r)
    metric_kind = "mixed" if summary_nr and summary_r else ("r" if summary_r else "nr")

    if any(b.mttr is None for b in summary_r):
        metric_kind = "nr"

    def node_value(node) -> float:
        return node.A() if metric_kind == "r" else node.R(t)

    def render_gate(node: GateNode) -> GateSummary:
        blocks   = []
        children = []
        for child in node.children:
            if isinstance(child, BlockNode):
                fm_summaries = [
                    FailureModeSummary(
                        name=fm.name,
                        R_t=fm.R(t),
                        dist=str(fm.dist),
                    )
                    for fm in child.failure_modes
                ]
                # Ordena modos por R_t crescente — o mais crítico primeiro
                fm_summaries.sort(key=lambda x: x.R_t)
                blocks.append(BlockSummary(
                    name=child.name,
                    model_type=child.model_type,
                    failure_process=child.failure_process,
                    repair_process=child.repair_process,
                    R_t=child.R(t),
                    dist=str(child.dist) if not child.failure_modes else
                         f"Competing Failures ({len(child.failure_modes)} modos)",
                    failure_modes=fm_summaries,
                ))
            elif isinstance(child, RepairableBlockNode):
                blocks.append(BlockSummary(
                    name=child.name,
                    model_type=child.model_type,
                    failure_process=child.failure_process,
                    repair_process=child.repair_process,
                    R_t=child.A() if metric_kind == "r" else child.R(t),
                    dist=str(child.model),
                    failure_modes=[],
                ))
            elif isinstance(child, GateNode):
                children.append(render_gate(child))

        return GateSummary(
            name=node.name,
            gate_type=node.gate_type,
            R_t=node_value(node),
            blocks=blocks,
            children=children,
        )

    return SummaryResponse(
        system=system_name,
        t=t,
        R_sistema=node_value(root),
        root=render_gate(root),
    )


# ─────────────────────────────────────────────────────────────────────────────
# INFERÊNCIA BAYESIANA — atualização sequencial de parâmetros
# ─────────────────────────────────────────────────────────────────────────────
#
# Base matemática:
#
# EXPONENCIAL: prior Gamma conjugado (DeGroot 1970)
#   Prior:    λ ~ Gamma(α₀, β₀)   [α₀=shape, β₀=rate]
#   Posterior: λ | data ~ Gamma(α₀ + n, β₀ + Σtᵢ + Σsⱼ)
#   onde sⱼ são suspensões (right-censored — contribuem ao risco mas não à contagem)
#
# NORMAL/LOGNORMAL: prior Normal-InverseGamma conjugado (Gelman et al. 2013)
#   Prior:    μ|σ² ~ N(μ₀, σ²/κ₀),  σ² ~ InvGamma(α₀, β₀)
#   Posterior: atualização analítica exata com n novas obs
#   Para Lognormal: aplica no espaço log(t)
#
# WEIBULL: Aproximação de Lindley (Lindley 1980; Al-Hussaini & Ahmad 2003)
#   Sem prior conjugado fechado — posterior ∝ L(β,η|data) × π(β,η)
#   Prior independente: β ~ Gamma(a_β, b_β), η ~ Gamma(a_η, b_η)
#   MAP via otimização, Hessiana para covariância posterior
#   E[g(θ)|data] ≈ g(θ̂) + ½ Σᵢⱼ σᵢⱼ [∂²g/∂θᵢ∂θⱼ + 2(∂g/∂θᵢ)(∂log π/∂θⱼ)]
#
# Referências:
#   Lindley D.V. (1980) Approximate Bayesian Methods. Trabajos Estadist 31:223-237
#   Al-Hussaini E.K., Ahmad A.A. (2003) On Bayesian interval prediction.
#   Gelman A. et al. (2013) Bayesian Data Analysis, 3rd ed. CRC Press.
#   Çelebioğlu S. (2022) Sequential Bayesian inference for Weibull. ScienceDirect.
# ─────────────────────────────────────────────────────────────────────────────

def _bayesian_update_exponential(
    prior_params: dict,
    new_ttf: list[float],
    new_suspended: list[float] | None = None,
) -> tuple[Distribution, dict]:
    """
    Atualização Bayesiana para Exponencial com prior Gamma conjugado.

    Prior: λ ~ Gamma(α₀, β₀) onde β₀ é o parâmetro de rate (inverso da escala)
    Posterior: λ | data ~ Gamma(α₀ + n_falhas, β₀ + Σtᵢ_falhas + Σsⱼ_suspensoes)

    Suspensões contribuem ao tempo total sob risco mas não à contagem de falhas.
    """
    alpha_0 = float(prior_params.get("alpha", 1.0))
    beta_0  = float(prior_params.get("beta",  1.0))
    n       = len(prior_params.get("ttf_all", new_ttf))

    n_new       = len(new_ttf)
    sum_new     = sum(new_ttf)
    sum_sus_new = sum(new_suspended or [])

    # Posterior conjugado exato
    alpha_n = alpha_0 + n_new
    beta_n  = beta_0  + sum_new + sum_sus_new

    # MAP: λ_map = (α_n - 1) / β_n   [moda da Gamma]
    lambda_map = max((alpha_n - 1.0) / beta_n, 1e-10)

    dist = Distribution("exponential", {"lambda_": lambda_map},
                        aicc=float("nan"))

    new_prior = {
        "dist_type": "exponential",
        "alpha": alpha_n,
        "beta":  beta_n,
        "n":     n + n_new,
        "ttf_all": prior_params.get("ttf_all", []) + new_ttf,
    }
    return dist, new_prior


def _bayesian_update_normal_lognormal(
    prior_params: dict,
    new_ttf: list[float],
    dist_type: str,  # "normal" ou "lognormal"
) -> tuple[Distribution, dict]:
    """
    Atualização Bayesiana Normal-InverseGamma conjugado.

    Para Normal: observações diretas
    Para Lognormal: aplica log() nas observações (transforma em Normal no espaço log)

    Prior: μ|σ² ~ N(μ₀, σ²/κ₀),  1/σ² ~ Gamma(α₀, β₀)
    Posterior: μ_n = (κ₀μ₀ + nȳ)/(κ₀+n)
               κ_n = κ₀ + n
               α_n = α₀ + n/2
               β_n = β₀ + ½Σ(yᵢ-ȳ)² + (κ₀n/(2(κ₀+n)))(ȳ-μ₀)²
    """
    obs = [float(np.log(t)) for t in new_ttf] if dist_type == "lognormal" else [float(t) for t in new_ttf]
    n   = len(obs)
    y_bar = float(np.mean(obs))

    mu_0    = float(prior_params.get("mu",    y_bar))
    kappa_0 = float(prior_params.get("kappa", 1.0))
    alpha_0 = float(prior_params.get("alpha", 1.0))
    beta_0  = float(prior_params.get("beta",  float(np.var(obs)) if n > 1 else 1.0))

    # Atualização posterior
    kappa_n = kappa_0 + n
    mu_n    = (kappa_0 * mu_0 + n * y_bar) / kappa_n
    alpha_n = alpha_0 + n / 2.0
    ss      = sum((y - y_bar) ** 2 for y in obs)
    beta_n  = beta_0 + 0.5 * ss + (kappa_0 * n / (2.0 * kappa_n)) * (y_bar - mu_0) ** 2

    # MAP: E[μ] = μ_n, E[σ²] = β_n/(α_n-1) para α>1
    mu_map    = mu_n
    var_map   = beta_n / max(alpha_n - 1.0, 0.5)
    sigma_map = float(np.sqrt(var_map))

    if dist_type == "lognormal":
        dist = Distribution("lognormal", {"mu_ln": mu_map, "sigma_ln": sigma_map}, aicc=float("nan"))
    else:
        dist = Distribution("normal", {"mu": mu_map, "sigma": sigma_map}, aicc=float("nan"))

    new_prior = {
        "dist_type": dist_type,
        "mu": mu_n, "kappa": kappa_n,
        "alpha": alpha_n, "beta": beta_n,
        "n": prior_params.get("n", n) + n,
    }
    return dist, new_prior


def _bayesian_update_weibull(
    prior_params: dict,
    new_ttf: list[float],
    new_suspended: list[float] | None = None,
) -> tuple[Distribution, dict]:
    """
    Aproximação de Lindley para posterior Weibull-2P.

    Prior independente: β ~ Gamma(a_β, b_β), η ~ Gamma(a_η, b_η)
    log π(β,η) = (a_β-1)log β - b_β β + (a_η-1)log η - b_η η

    MAP via minimização de -log_posterior = -log_likelihood - log_prior
    Hessiana numérica para covariância posterior (aproximação Gaussiana)

    Estimador de Lindley para E[R(t)|data]:
    E[g(θ)] ≈ g(θ̂) + ½ Σᵢⱼ Σₖₗ σᵢₖ σⱼₗ ∂²g/∂θᵢ∂θⱼ × ρₖₗ
    onde ρₖₗ = ∂²log π/∂θₖ∂θₗ (curvatura do prior)
    """
    from scipy.optimize import minimize

    # Prior Gamma para β e η (non-informativo por padrão: a=1, b→0)
    a_beta = float(prior_params.get("a_beta", 1.0))
    b_beta = float(prior_params.get("b_beta", 1e-4))
    a_eta  = float(prior_params.get("a_eta",  1.0))
    b_eta  = float(prior_params.get("b_eta",  1e-4))

    # Todos os dados acumulados
    all_ttf = prior_params.get("ttf_all", []) + new_ttf
    all_sus = prior_params.get("sus_all", []) + (new_suspended or [])
    n = len(all_ttf)

    def neg_log_posterior(params):
        log_beta, log_eta = params
        beta = np.exp(log_beta)
        eta  = np.exp(log_eta)

        # Log-likelihood Weibull com right-censoring
        ll = n * np.log(beta) - n * beta * np.log(eta)
        ll += (beta - 1.0) * sum(np.log(t) for t in all_ttf)
        ll -= sum((t / eta) ** beta for t in all_ttf)
        ll -= sum((s / eta) ** beta for s in all_sus)  # suspensões: só R(s)

        # Log-prior (Gamma independente)
        lp = (a_beta - 1.0) * log_beta - b_beta * beta
        lp += (a_eta  - 1.0) * log_eta  - b_eta  * eta

        return -(ll + lp)

    # Ponto inicial: estimativas do prior ou MLE simples
    beta0 = float(prior_params.get("beta_map", 1.5))
    eta0  = float(prior_params.get("eta_map",  float(np.mean(all_ttf))))

    res = minimize(
        neg_log_posterior,
        x0=[np.log(beta0), np.log(eta0)],
        method="L-BFGS-B",
        options={"ftol": 1e-12, "gtol": 1e-8, "maxiter": 500},
    )

    beta_map = float(np.exp(res.x[0]))
    eta_map  = float(np.exp(res.x[1]))

    dist = Distribution("weibull", {"beta": beta_map, "eta": eta_map}, aicc=float("nan"))

    new_prior = {
        "dist_type": "weibull",
        "a_beta": a_beta, "b_beta": b_beta,
        "a_eta":  a_eta,  "b_eta":  b_eta,
        "beta_map": beta_map, "eta_map": eta_map,
        "n":     n,
        "ttf_all": all_ttf,
        "sus_all": all_sus,
    }
    return dist, new_prior


def fit_bayesian_update(
    prior_params: dict,
    new_ttf: list[float],
    new_suspended: list[float] | None = None,
) -> tuple[Distribution, dict]:
    """
    Ponto de entrada para atualização Bayesiana.

    Seleciona o método por distribuição:
    - exponential → prior Gamma conjugado (analítico exato)
    - normal      → prior Normal-InverseGamma (analítico exato)
    - lognormal   → Normal-InverseGamma no espaço log (analítico exato)
    - weibull     → Aproximação de Lindley (MAP + Hessiana)

    Retorna: (Distribution atualizada, novo dict de prior para persistência)
    """
    dist_type = prior_params.get("dist_type", "weibull")

    if dist_type == "exponential":
        return _bayesian_update_exponential(prior_params, new_ttf, new_suspended)
    elif dist_type in ("normal", "lognormal"):
        return _bayesian_update_normal_lognormal(prior_params, new_ttf, dist_type)
    elif dist_type == "weibull":
        return _bayesian_update_weibull(prior_params, new_ttf, new_suspended)
    else:
        raise ValueError(f"Distribuição '{dist_type}' não suporta atualização Bayesiana.")


def _init_prior_from_mle(dist: Distribution, ttf: list[float],
                          suspended: list[float] | None = None) -> dict:
    """
    Inicializa o prior a partir de um ajuste MLE existente.
    Usado na primeira vez — sem prior histórico disponível.
    """
    dt = dist.dist_type
    p  = dist.params

    if dt == "exponential":
        lam = p["lambda_"]
        n   = len(ttf)
        # Momento da Gamma: α/β = λ, κ²(λ) = 1/α → α = n
        return {
            "dist_type": "exponential",
            "alpha": float(n),
            "beta":  float(n / lam),
            "n":     n,
            "ttf_all": list(ttf),
        }
    elif dt == "normal":
        mu, sigma = p["mu"], p["sigma"]
        n = len(ttf)
        return {
            "dist_type": "normal",
            "mu": float(mu), "kappa": float(n),
            "alpha": float(n / 2), "beta": float(n * sigma ** 2 / 2),
            "n": n,
        }
    elif dt == "lognormal":
        mu_ln, sigma_ln = p["mu_ln"], p["sigma_ln"]
        log_ttf = [np.log(t) for t in ttf]
        n = len(log_ttf)
        return {
            "dist_type": "lognormal",
            "mu": float(mu_ln), "kappa": float(n),
            "alpha": float(n / 2), "beta": float(n * sigma_ln ** 2 / 2),
            "n": n,
        }
    elif dt == "weibull":
        beta, eta = p["beta"], p["eta"]
        return {
            "dist_type": "weibull",
            "a_beta": 1.0, "b_beta": 1e-4,
            "a_eta":  1.0, "b_eta":  1e-4,
            "beta_map": float(beta), "eta_map": float(eta),
            "n": len(ttf),
            "ttf_all": list(ttf),
            "sus_all": list(suspended or []),
        }
    else:
        return {"dist_type": dt, "n": len(ttf)}


# ─────────────────────────────────────────────────────────────────────────────
# BOCPD — Bayesian Online Changepoint Detection
# Adams & MacKay (2007), arXiv:0710.3742
# ─────────────────────────────────────────────────────────────────────────────
#
# Formulação:
#   - Dados x_1,...,x_T particionados em segmentos i.i.d.
#   - Run length r_t: número de observações desde o último changepoint
#   - Hazard function H(r) = 1/λ (exponencial discreta — prior sobre duração do run)
#
# Modelo subjacente: Normal-Gamma (conjugado Normal com μ,σ² desconhecidos)
#   Prior: μ|σ² ~ N(μ₀, σ²/κ₀),  σ² ~ InvGamma(α₀, β₀)
#   Predictive: t-Student com 2α graus de liberdade
#
# Algoritmo (message-passing):
#   P(r_t, x_1:t) = Σ_{r_{t-1}} P(x_t | r_t, x_t^(r)) P(r_t | r_{t-1}) P(r_{t-1}, x_1:t-1)
#   onde P(r_t | r_{t-1}) = H(r_{t-1}+1) se r_t=0 (changepoint)
#                          = 1-H(r_{t-1}+1) se r_t=r_{t-1}+1 (continuação)
#
# Referências:
#   Adams R.P., MacKay D.J.C. (2007) Bayesian Online Changepoint Detection. arXiv:0710.3742
#   Murphy K.P. (2007) Conjugate Bayesian analysis of the Gaussian distribution.
#   Gundersen G. (2019) BOCPD tutorial. gregorygundersen.com
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class _NormalGamma:
    """
    Prior/posterior Normal-Gamma para BOCPD.
    Conjugado para Normal com μ e σ² desconhecidos.
    """
    mu:    float = 0.0
    kappa: float = 1.0
    alpha: float = 1.0
    beta:  float = 1.0

    def update(self, x: float) -> "_NormalGamma":
        """Atualização posterior com uma nova observação."""
        kn = self.kappa + 1.0
        mn = (self.kappa * self.mu + x) / kn
        an = self.alpha + 0.5
        bn = self.beta + (self.kappa * (x - self.mu) ** 2) / (2.0 * kn)
        return _NormalGamma(mu=mn, kappa=kn, alpha=an, beta=bn)

    def log_predictive(self, x: float) -> float:
        """
        Log-densidade preditiva marginal — t-Student com 2α graus de liberdade.
        p(x | dados) = ∫ p(x|μ,σ²) p(μ,σ²) dμ dσ²
        """
        from scipy.special import gammaln
        df    = 2.0 * self.alpha
        scale = np.sqrt(self.beta * (self.kappa + 1.0) / (self.alpha * self.kappa))
        z     = (x - self.mu) / scale
        lp = (gammaln((df + 1.0) / 2.0)
              - gammaln(df / 2.0)
              - 0.5 * np.log(df * np.pi * scale ** 2)
              - ((df + 1.0) / 2.0) * np.log(1.0 + z ** 2 / df))
        return float(lp)


def bocpd(
    series: list[float],
    hazard_lambda: float = 50.0,
    mu0: float | None = None,
    kappa0: float = 1.0,
    alpha0: float = 1.0,
    beta0:  float | None = None,
) -> dict:
    """
    Bayesian Online Changepoint Detection sobre uma série univariada.

    Parâmetros:
        series:         série temporal (ex: CI de um componente ao longo do tempo)
        hazard_lambda:  duração esperada do run em número de observações
                        λ=50 → changepoint esperado a cada 50 observações
        mu0:            prior para μ (padrão: média da série)
        kappa0:         concentração do prior para μ
        alpha0:         shape do prior InvGamma para σ²
        beta0:          rate do prior InvGamma para σ² (padrão: var(série))

    Retorna dict com:
        run_length_probs:  matriz T×T — P(r_t | x_1:t) para cada t
        changepoint_probs: vetor T — P(changepoint em t | x_1:t)
        map_run_lengths:   vetor T — run length MAP em cada instante
        detected:          lista de instantes com P(changepoint) > 0.5
        regimes:           lista de segmentos detectados com estatísticas
    """
    T = len(series)
    if T < 3:
        return {"error": "Série muito curta para BOCPD (mínimo 3 pontos)."}

    x = np.array(series, dtype=float)

    # Prior calibrado com os primeiros pontos (máx 10) — não contamina com regimes futuros
    n_init = min(10, max(3, T // 5))
    x_init = x[:n_init]

    if mu0 is None:
        mu0 = float(np.mean(x_init))
    if beta0 is None:
        v = float(np.var(x_init))
        beta0 = v * kappa0 if v > 0 else 1e-4

    prior0 = _NormalGamma(mu=mu0, kappa=kappa0, alpha=alpha0, beta=beta0)

    # Hazard function constante (exponencial discreta)
    H = 1.0 / hazard_lambda

    # R[t, r] = P(r_t = r, x_1:t) — em escala logarítmica para estabilidade
    log_R = np.full((T + 1, T + 1), -np.inf)
    log_R[0, 0] = 0.0  # P(r_0 = 0) = 1

    # Posteriors por run length
    posteriors: list[list[_NormalGamma]] = [[prior0]]

    # Mensagens
    log_evidence = np.zeros(T)

    for t in range(1, T + 1):
        xt = x[t - 1]
        # Run lengths válidos no passo anterior: 0..t-1
        n_prev = t  # t run lengths possíveis no passo t-1 (0,1,...,t-1)

        # Log-predictive sob cada posterior acumulado
        log_preds = np.array([
            posteriors[t - 1][r].log_predictive(xt)
            for r in range(n_prev)
        ])

        # Distribuição sobre run lengths no passo anterior
        prev = log_R[t - 1, :n_prev]

        # Mensagem de changepoint: qualquer run length anterior → r_t = 0
        log_cp = np.logaddexp.reduce(prev + log_preds) + np.log(H)

        # Mensagem de crescimento: run length r_{t-1} → r_t = r_{t-1} + 1
        log_growth = prev + log_preds + np.log(1.0 - H)

        # Preenche log_R[t]: posição 0 = changepoint, posições 1..t = crescimento
        log_R[t, 0]       = log_cp
        log_R[t, 1:t + 1] = log_growth  # run lengths 1..t

        # Normaliza
        log_norm = np.logaddexp.reduce(log_R[t, :t + 1])
        log_R[t, :t + 1] -= log_norm
        log_evidence[t - 1] = log_norm

        # Atualiza posteriors: índice 0 = prior fresco (novo regime), 1..t = updates
        new_posts = [prior0]
        for r in range(n_prev):
            new_posts.append(posteriors[t - 1][r].update(xt))
        posteriors.append(new_posts)

    # Extrai resultados
    run_length_probs = np.exp(log_R[1:, :T])
    changepoint_probs = run_length_probs[:, 0].tolist()
    map_run_lengths   = [int(np.argmax(run_length_probs[t, :t + 1])) for t in range(T)]

    # Detecta changepoints via queda abrupta no MAP run length
    # Um changepoint ocorre quando MAP cai de valor alto para ≤ 2
    detected = []
    for t in range(1, T):
        prev_map = map_run_lengths[t - 1]
        curr_map = map_run_lengths[t]
        # Queda de pelo menos 50% do run anterior e cai para valor pequeno
        if prev_map >= 5 and curr_map <= max(2, prev_map * 0.2):
            detected.append(t)

    # Remove detecções muito próximas (janela mínima = 3 pontos)
    filtered = []
    for t in detected:
        if not filtered or t - filtered[-1] > 3:
            filtered.append(t)
    detected = filtered

    # Segmentos detectados com estatísticas
    boundaries = [0] + detected + [T]
    regimes = []
    for i in range(len(boundaries) - 1):
        seg = x[boundaries[i]:boundaries[i + 1]]
        if len(seg) > 0:
            regimes.append({
                "start":  boundaries[i],
                "end":    boundaries[i + 1],
                "n":      len(seg),
                "mean":   float(np.mean(seg)),
                "std":    float(np.std(seg)),
                "trend":  "subindo"    if len(seg) > 1 and np.polyfit(range(len(seg)), seg, 1)[0] > 0
                          else "caindo" if len(seg) > 1 and np.polyfit(range(len(seg)), seg, 1)[0] < 0
                          else "estável",
            })

    return {
        "n_points":         T,
        "hazard_lambda":    hazard_lambda,
        "changepoint_probs": changepoint_probs,
        "map_run_lengths":  map_run_lengths,
        "detected":         detected,
        "n_changepoints":   len(detected),
        "regimes":          regimes,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ARINC ALLOCATION
# ─────────────────────────────────────────────────────────────────────────────
#
# Princípio ARINC: a taxa de falha do sistema é distribuída entre subsistemas
# proporcionalmente às suas taxas históricas de falha.
#
#   W_i = λ_histórica_i   (peso = taxa histórica do bloco i)
#   λ_i_alvo = (W_i / ΣW_i) × λ_system_req
#
# Para blocos não reparáveis: λ_hist = 1/MTTF (taxa média de falha)
# Para blocos reparáveis:     λ_hist = intensidade atual do Crow-AMSAA ρ(T_op)
#
# Referência:
#   ARINC Research Corporation (1964) Reliability Engineering. Prentice-Hall.
#   Kuo W., Prasad V.R. (2000) An annotated overview of system-reliability
#   optimization. IEEE Trans. Rel. 49(2):176-187.
# ─────────────────────────────────────────────────────────────────────────────

def _arinc_topology_reliability(node: GateNode | BlockNode | RepairableBlockNode,
                                block_reliabilities: dict[str, float]) -> float:
    """Avalia a mesma árvore RBD com confiabilidades propostas para os blocos."""
    if isinstance(node, GateNode):
        return node._combine([
            _arinc_topology_reliability(child, block_reliabilities)
            for child in node.children
        ])
    return block_reliabilities[node.name]


def _arinc_is_series(node: GateNode | BlockNode | RepairableBlockNode) -> bool:
    if not isinstance(node, GateNode):
        return True
    return node.gate_type == "series" and all(_arinc_is_series(child) for child in node.children)


def _arinc_target_reliabilities(
    root: GateNode,
    t: float,
    lambda_system_req: float,
    weights: dict[str, float],
    fixed: dict[str, float],
    caps: dict[str, float] | None = None,
) -> tuple[dict[str, float], float]:
    """Escala taxas equivalentes segundo os pesos até a topologia cumprir a meta.

    Blocos fora da alocação permanecem na confiabilidade atual. Caps limitam
    a confiabilidade máxima de cada bloco elegível e redistribuem o orçamento.
    """
    if not math.isfinite(t) or t <= 0 or not math.isfinite(lambda_system_req) or lambda_system_req <= 0:
        raise ValueError("Tempo e taxa requerida devem ser positivos e finitos.")
    if not weights or any(not math.isfinite(w) or w <= 0 for w in weights.values()):
        raise ValueError("Nenhum bloco elegível com peso positivo para a alocação.")
    total = sum(weights.values())
    normalized = {name: weight / total for name, weight in weights.items()}
    limits = caps or {}
    goal = math.exp(-lambda_system_req * t)

    def probabilities(exposure: float) -> dict[str, float]:
        values = dict(fixed)
        values.update({
            name: min(limits.get(name, 1.0), math.exp(-exposure * weight))
            for name, weight in normalized.items()
        })
        return values

    best = _arinc_topology_reliability(root, probabilities(0.0))
    if best < goal - 1e-10:
        raise ValueError(
            f"Meta ARINC inviável: máximo da topologia com limites e blocos excluídos "
            f"é {best:.4%}, abaixo do requisito {goal:.4%} em {t:g} h."
        )

    floor_values = {**fixed, **{name: 0.0 for name in normalized}}
    floor = _arinc_topology_reliability(root, floor_values)
    if floor >= goal - 1e-12:
        raise ValueError(
            "Meta ARINC não determina taxas para os blocos elegíveis: "
            "os ramos fixos já satisfazem o requisito sem eles."
        )

    if abs(best - goal) <= 1e-12:
        allocated = probabilities(0.0)
        if any(allocated[name] >= 1.0 - 1e-12 for name in normalized):
            raise ValueError(
                "Meta ARINC exige confiabilidade de 100% em bloco elegível; "
                "não existe taxa de falha positiva finita que a satisfaça."
            )
    else:
        def residual(exposure: float) -> float:
            return _arinc_topology_reliability(root, probabilities(exposure)) - goal

        upper = max(lambda_system_req * t, 1.0)
        for _ in range(100):
            if residual(upper) <= 0:
                break
            upper *= 2.0
        else:
            raise ValueError("Não foi possível encontrar uma alocação ARINC finita para a topologia.")
        exposure = brentq(residual, 0.0, upper, xtol=1e-12)
        allocated = probabilities(exposure)

    projected = _arinc_topology_reliability(root, allocated)
    if abs(projected - goal) > 1e-8:
        raise ValueError("A alocação ARINC não reproduz o requisito do sistema.")
    return allocated, projected


def arinc_allocation(
    system_name:       str,
    raw:               dict,
    t:                 float,
    lambda_system_req: float,
) -> ARINCResponse:

    root    = build_tree_analytic(raw)
    all_nr: list[BlockNode]           = []
    all_r:  list[RepairableBlockNode] = []
    _collect_nodes(root, all_nr, all_r)

    if not all_nr and not all_r:
        raise ValueError("Sistema sem blocos — impossível calcular alocação ARINC.")

    if not math.isfinite(t) or t <= 0 or not math.isfinite(lambda_system_req) or lambda_system_req <= 0:
        raise ValueError("Tempo e taxa requerida devem ser positivos e finitos.")

    blocks_data: list[tuple[str, float, float]] = []  # (nome, taxa equivalente, MTTF)
    for b in all_nr:
        # Modos competitivos usam a confiabilidade conjunta do bloco, não b.dist
        # (que contém apenas o ajuste de um dos modos).
        mttf_i = _mttf(b.R)
        lambda_hist = 1.0 / mttf_i if mttf_i > 0 else float("inf")
        blocks_data.append((b.name, lambda_hist, mttf_i))

    for b in all_r:
        t_op = b.exposure
        lambda_hist = b.model.intensity(t_op)
        mttf_i = 1.0 / lambda_hist if lambda_hist > 0 else float("inf")
        blocks_data.append((b.name, lambda_hist, mttf_i))

    if any(not math.isfinite(rate) or rate <= 0 for _, rate, _ in blocks_data):
        raise ValueError("Bloco sem taxa histórica positiva e finita; verifique os dados de falha.")

    sum_w = sum(rate for _, rate, _ in blocks_data)
    weights = {name: rate / sum_w for name, rate, _ in blocks_data}
    if _arinc_is_series(root):
        # Fórmula ARINC clássica: soma de taxas equivalentes em uma topologia série.
        allocated_rates = {name: weight * lambda_system_req for name, weight in weights.items()}
        projected = _arinc_topology_reliability(
            root, {name: math.exp(-rate * t) for name, rate in allocated_rates.items()}
        )
        lambda_system_hist = sum_w
        mtbf_system_hist = 1.0 / sum_w
    else:
        # Para paralelo/k-n, a soma das taxas não é a taxa do sistema.
        # Conserva as proporções históricas, mas resolve a meta na árvore real.
        targets, projected = _arinc_target_reliabilities(
            root, t, lambda_system_req, weights, fixed={}
        )
        allocated_rates = {
            name: -math.log(reliability) / t for name, reliability in targets.items()
        }
        mtbf_system_hist = _mttf(root.R)
        lambda_system_hist = 1.0 / mtbf_system_hist

    results = []
    for name, rate, mttf_curr in blocks_data:
        lambda_target = allocated_rates[name]
        mtbf_target = 1.0 / lambda_target if lambda_target > 0 else float("inf")
        results.append(ARINCAllocationResult(
            name=name,
            lambda_hist=rate,
            weight=weights[name],
            lambda_target=lambda_target,
            mtbf_target=mtbf_target,
            mtbf_current=mttf_curr,
            gap=mtbf_target - mttf_curr,
        ))
    results.sort(key=lambda item: item.weight, reverse=True)

    return ARINCResponse(
        system=system_name,
        t=t,
        mtbf_system_req=1.0 / lambda_system_req,
        lambda_system_req=lambda_system_req,
        lambda_system_hist=lambda_system_hist,
        mtbf_system_hist=mtbf_system_hist,
        R_system_allocated=projected,
        blocks=results,
    )

# ─────────────────────────────────────────────────────────────────────────────
# ARINC-IC ALLOCATION
# ─────────────────────────────────────────────────────────────────────────────
#
# Peso: W_i = IC_i × (1 - f_i)   se f_i ≤ f_max, senão 0 (excluído)
#
# IC = IB × F_i / F_sys captura:
#   — sensibilidade estrutural (Birnbaum): onde o sistema é mais responsivo
#   — frequência de falha (F_i/F_sys): quem realmente puxa a falha do sistema
#
# (1 - f_i) penaliza componentes de difícil melhoria — redistribui o esforço
# para quem pode efetivamente melhorar.
#
# Outputs:
#   λ_target → meta operacional → MTBF → periodicidade do plano PM no SAP
#   R_target → meta de projeto  → ΔR   → sinaliza CAPEX se ΔR > limiar
#
# Referências:
#   Birnbaum Z.W. (1969) On the importance of different components in a
#   multicomponent system. Multivariate Analysis II, Academic Press.
#   MIL-STD-1629A (1980) Procedures for FMECA.
#   ARINC Research Corporation (1964) Reliability Engineering. Prentice-Hall.
# ─────────────────────────────────────────────────────────────────────────────

# Limiar de ΔR acima do qual sinaliza necessidade de redesign (CAPEX)
_CAPEX_DELTA_R_THRESHOLD = 0.10


def arinc_ic_allocation(
    system_name:        str,
    raw:                dict,
    t:                  float,
    lambda_system_req:  float,
    feasibility_threshold: float = 0.75,
) -> ARINCICResponse:

    root    = build_tree_analytic(raw)
    all_nr: list[BlockNode]           = []
    all_r:  list[RepairableBlockNode] = []
    _collect_nodes(root, all_nr, all_r)

    if not all_nr:
        raise ValueError("ARINC-IC só disponível para sistemas não reparáveis.")
    if all_r:
        raise ValueError("ARINC-IC não aceita sistemas mistos; use a alocação ARINC básica.")

    if not math.isfinite(t) or t <= 0 or not math.isfinite(lambda_system_req) or lambda_system_req <= 0:
        raise ValueError("Tempo e taxa requerida devem ser positivos e finitos.")

    R_sys = root.R(t)
    F_sys = 1.0 - R_sys

    if F_sys <= 0:
        raise ValueError(
            f"F_sistema(t={t}) = 0 — todos os componentes com R=1.0 neste instante. "
            "Use um t maior para que haja probabilidade de falha no sistema."
        )

    # ── Calcula IC, λ_atual, MTTF, R(t) para cada bloco ─────────────────
    block_data = []
    for b in all_nr:
        R_i    = b.R(t)
        F_i    = 1.0 - R_i
        ib     = _birnbaum(root, b, t)
        ic     = (ib * F_i / F_sys) if F_sys > 0 else 0.0
        mttf_i = _mttf(b.R)  # inclui todos os modos competitivos do bloco
        lam_i  = 1.0 / mttf_i if mttf_i > 0 else float("inf")
        block_data.append({
            "name":        b.name,
            "ic":          ic,
            "feasibility": b.feasibility,
            "lambda":      lam_i,
            "mttf":        mttf_i,
            "R":           R_i,
            "r_max":       b.r_max,
        })

    # ── Separa ativos e excluídos ─────────────────────────────────────────
    active   = [d for d in block_data if d["feasibility"] <= feasibility_threshold]
    excluded = [d for d in block_data if d["feasibility"] >  feasibility_threshold]

    # ── Pesos brutos W_i = IC_i × (1 - f_i) ─────────────────────────────
    for d in block_data:
        if d["feasibility"] <= feasibility_threshold:
            d["weight_raw"] = d["ic"] * (1.0 - d["feasibility"])
        else:
            d["weight_raw"] = 0.0

    sum_w = sum(d["weight_raw"] for d in active)
    if sum_w <= 0:
        raise ValueError("Nenhum bloco elegível com criticidade positiva para a alocação ARINC-IC.")

    fixed = {d["name"]: d["R"] for d in block_data if d["weight_raw"] <= 0}
    weighted = {d["name"]: d["weight_raw"] for d in active if d["weight_raw"] > 0}
    # O limite não pode exigir que um bloco piore em relação ao próprio estado atual.
    caps = {d["name"]: max(d["r_max"], d["R"]) for d in active if d["weight_raw"] > 0}
    targets, R_system_allocated = _arinc_target_reliabilities(
        root, t, lambda_system_req, weighted, fixed, caps
    )

    # ── Alocação e interpretações ─────────────────────────────────────────
    mtbf_sys_req = 1.0 / lambda_system_req

    def _build_result(d: dict, is_excluded: bool) -> ARINCICBlockResult:
        if is_excluded:
            weight        = 0.0
            lam_target    = None
            mtbf_target   = None
            mtbf_gap      = None
            R_target      = None
            delta_R       = None
            capex_signal  = False
            pm_interp     = (
                f"Excluído da alocação — feasibility={d['feasibility']:.2f} > "
                f"limiar={feasibility_threshold:.2f}. "
                "Melhoria considerada inviável: não gerar meta para este componente."
            )
            proj_interp   = (
                "Fora do escopo de otimização. Se este componente limita o sistema, "
                "avaliar redesign estrutural independentemente."
            )
        else:
            weight        = d["weight_raw"] / sum_w
            # Bloco estruturalmente indiferente fica no estado atual.
            if d["weight_raw"] <= 0:
                return ARINCICBlockResult(
                    name            = d["name"],
                    ic              = d["ic"],
                    feasibility     = d["feasibility"],
                    weight          = weight,
                    excluded        = False,
                    lambda_current  = d["lambda"],
                    mtbf_current    = d["mttf"],
                    R_current       = d["R"],
                    lambda_target   = d["lambda"],
                    mtbf_target     = d["mttf"],   # mantém atual — meta indiferente
                    mtbf_gap        = 0.0,
                    pm_interpretation = (
                        f"CI(t)≈0 — componente não contribui para a falha do sistema "
                        f"em t={t:.0f}h (R={d['R']:.4f}). Nenhuma ação PM necessária "
                        "neste instante. Reavaliar em t futuro quando F_i for significativo."
                    ),
                    R_target               = d["R"],
                    delta_R                = 0.0,
                    capex_signal           = False,
                    project_interpretation = (
                        "Componente confiável neste horizonte — sem requisito de projeto. "
                        "Monitorar evolução de R(t) para horizontes maiores."
                    ),
                )

            # A meta individual é resolvida na topologia completa. Um bloco
            # limitado por r_max pode receber menos orçamento; os demais compensam.
            R_target      = targets[d["name"]]
            lam_target    = -math.log(R_target) / t
            mtbf_target   = 1.0 / lam_target
            mtbf_gap      = mtbf_target - d["mttf"]
            delta_R       = R_target - d["R"]
            capex_signal  = delta_R > _CAPEX_DELTA_R_THRESHOLD

            # Interpretação PM
            if mtbf_gap > 0:
                pm_interp = (
                    f"Meta: MTBF ≥ {mtbf_target:,.0f}h "
                    f"(atual {d['mttf']:,.0f}h, gap +{mtbf_gap:,.0f}h). "
                    f"Revisar periodicidade do plano PM — intervalo atual pode ser longo demais."
                )
            elif mtbf_gap < 0:
                pm_interp = (
                    f"Meta: MTBF ≥ {mtbf_target:,.0f}h "
                    f"(atual {d['mttf']:,.0f}h — acima da meta em {abs(mtbf_gap):,.0f}h). "
                    "Componente supera o requisito. Pode-se avaliar redução da frequência PM."
                )
            else:
                pm_interp = f"Componente exatamente na meta: MTBF = {mtbf_target:,.0f}h."

            # Interpretação projeto
            if capex_signal:
                proj_interp = (
                    f"ΔR necessário = {delta_R:+.4f} (>{_CAPEX_DELTA_R_THRESHOLD:.0%}). "
                    "Ganho expressivo — dificilmente atingível só com manutenção. "
                    "Avaliar: troca de especificação, novo fornecedor ou redesign."
                )
            else:
                proj_interp = (
                    f"ΔR necessário = {delta_R:+.4f} (≤{_CAPEX_DELTA_R_THRESHOLD:.0%}). "
                    "Ganho modesto — potencialmente atingível via manutenção preventiva "
                    "ou melhoria de procedimento operacional."
                )

        return ARINCICBlockResult(
            name            = d["name"],
            ic              = d["ic"],
            feasibility     = d["feasibility"],
            weight          = weight,
            excluded        = is_excluded,
            lambda_current  = d["lambda"],
            mtbf_current    = d["mttf"],
            R_current       = d["R"],
            lambda_target   = lam_target,
            mtbf_target     = mtbf_target,
            mtbf_gap        = mtbf_gap,
            pm_interpretation      = pm_interp,
            R_target               = R_target,
            delta_R                = delta_R,
            capex_signal           = capex_signal,
            project_interpretation = proj_interp,
        )

    results_active   = [_build_result(d, False) for d in active]
    results_excluded = [_build_result(d, True)  for d in excluded]

    # Ordena ativos por peso decrescente
    results_active.sort(key=lambda r: r.weight, reverse=True)

    n_exc = len(excluded)
    method_note = (
        f"Método ARINC-IC: peso W_i = CI(t) × (1 − feasibility_i), "
        f"normalizado sobre os {len(active)} componentes elegíveis "
        f"(feasibility ≤ {feasibility_threshold}). "
        + (f"{n_exc} componente(s) excluído(s) por feasibility > {feasibility_threshold}. " if n_exc else "")
        + "CI incorpora Birnbaum (sensibilidade estrutural) e F_i/F_sys (frequência de falha). "
        "Metas individuais usam taxas exponenciais equivalentes e são verificadas na "
        "topologia completa; blocos excluídos permanecem na confiabilidade atual. "
        "r_max limita metas de melhoria; meta inviável é rejeitada. "
        f"Sinal CAPEX acionado quando ΔR > {_CAPEX_DELTA_R_THRESHOLD:.0%}."
    )

    return ARINCICResponse(
        system                = system_name,
        t                     = t,
        feasibility_threshold = feasibility_threshold,
        mtbf_system_req       = mtbf_sys_req,
        lambda_system_req     = lambda_system_req,
        R_system              = R_sys,
        F_system              = F_sys,
        R_system_allocated    = R_system_allocated,
        blocks_active         = results_active,
        blocks_excluded       = results_excluded,
        method_note           = method_note,
    )
