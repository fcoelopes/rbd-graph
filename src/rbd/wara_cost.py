"""Long-run Weibull/Kijima II maintenance cost (Nguyen et al., 2016).

All recurrence calculations use normalized operating time t/eta.  At
intervention epochs W=(A/eta)**beta, W'=q**beta * min(W+Exp(1), cap).
The event-epoch stationary distribution is NOT the time-stationary law.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import logsumexp, roots_legendre


def fit_weibull_kijima_ii(intervals, q: float, censor: float = 0.) -> tuple[float, float]:
    """Conditional MLE (beta, eta), with fixed q, initially new.

    Intervals are consecutive operating times to CM on one item, not a
    sample of independent lifetimes; optional censor is trailing uptime.
    No historical PM can be inferred from an untyped TBF sequence.
    """
    x = np.asarray(intervals, dtype=float)
    if (x.ndim != 1 or x.size < 2 or not np.all(np.isfinite(x))
            or np.any(x <= 0) or not 0 <= q < 1
            or not math.isfinite(censor) or censor < 0):
        raise ValueError("WARA∞ exige ao menos dois TBF positivos em ordem cronológica, q em [0,1) e censura válida.")
    scale = float(np.mean(x))
    x = x / scale
    before = np.zeros(len(x) + (censor > 0))
    steps = np.r_[x, censor / scale] if censor > 0 else x
    for i in range(1, len(steps)):
        before[i] = q * (before[i-1] + steps[i-1])
    after = before + steps
    log_after = np.log(after)
    log_ratio = np.full_like(before, -np.inf)
    np.log(before / after, out=log_ratio, where=before > 0)
    n = len(x)

    def log_sum(beta):
        return float(logsumexp(beta * log_after + np.log(-np.expm1(beta * log_ratio))))

    def objective(log_beta):
        beta = math.exp(log_beta)
        # Profile out alpha=eta**(-beta); log likelihood up to a constant.
        return -(n*math.log(beta) + (beta-1)*log_after[:n].sum() - n*log_sum(beta))

    fit = minimize_scalar(objective, bounds=(math.log(.01), math.log(100.)),
                          method="bounded", options={"xatol": 1e-10})
    beta = math.exp(fit.x)
    if not fit.success or not .01001 < beta < 99.9:
        raise ValueError("O ajuste Weibull/GRP não convergiu para uma forma identificável.")
    eta = scale * math.exp((log_sum(beta) - math.log(n)) / beta)
    if not math.isfinite(eta) or eta <= 0:
        raise ValueError("Escala Weibull/GRP inválida.")
    return beta, eta


@lru_cache(maxsize=2)
def _quadrature(n=48):
    x, w = roots_legendre(n)
    return (x+1)/2, w/2


class StationaryWara:
    """Deterministic Markov approximation with linear mass projection.

    Integration of the truncated exponential transition is exact on the
    grid's linear basis. Rewards use Gauss-Legendre integration of survival.
    Grid and tail truncation are numerical approximations, not a mission.
    """

    def __init__(self, beta: float, q: float, cells: int = 256):
        if not math.isfinite(beta) or not .2 <= beta <= 100 or not 0 < q < 1:
            raise ValueError("WARA∞ estacionário: faixa numérica 0,2 ≤ beta ≤ 100 e 0 < q < 1.")
        self.beta, self.q, self.r = beta, q, q**beta
        self.cells = cells
        if not 1e-12 < self.r < .999:
            raise ValueError("Fator q^beta fora da faixa numericamente resolvida pelo WARA∞.")
        # For no PM, W∞ = sum_{k>=1} r^k E_k. Chernoff bound
        # P(W∞ > tail) <= exp(-28); the PM chains are stochastically dominated.
        terms = self.r ** np.arange(1, math.ceil(math.log(1e-14)/math.log(self.r))+1)
        theta = .5/self.r
        self.tail = (-np.log1p(-theta*terms).sum() + 28)/theta

    def evaluate(self, kind: str, parameter: float = math.inf) -> tuple[float, float]:
        """Return (mean uptime per event, probability event is corrective)."""
        b, q, r = self.beta, self.q, self.r
        if kind == "static":
            if parameter <= 0 or not math.isfinite(parameter):
                raise ValueError("Intervalo preventivo deve ser positivo e finito.")
            bound = math.exp(min(math.log(q/(1-q)*parameter)*b, math.log(self.tail)))
        elif kind == "failure_limit":
            if parameter <= 0 or not math.isfinite(parameter):
                raise ValueError("Limite de idade virtual deve ser positivo e finito.")
            bound = math.exp(min(math.log(q*parameter)*b, math.log(self.tail)))
        elif kind == "run_to_failure":
            bound = math.inf
        else:
            raise ValueError("Política WARA∞ desconhecida.")
        # Quadratically spaced nodes concentrate on the high-mass region.
        grid = min(bound, self.tail)*np.linspace(0, 1, self.cells+1)**2
        age = grid**(1/b)
        if kind == "static":
            duration = np.full_like(age, parameter)
        elif kind == "failure_limit":
            duration = np.maximum(parameter-age, 0)
        else:
            duration = np.full_like(age, np.inf)
        cap = (age+duration)**b
        # Fold negligible tail overflow into the final grid node.
        low = r*grid
        high = np.minimum(r*cap, grid[-1])
        left, right = grid[:-1], grid[1:]
        # Average tail probability on each interval equals E[linear ramp].
        # Tail=1 below low; exp(-(z-low)/r) until high; zero above high.
        flat = np.maximum(0, np.minimum(right, low[:,None])-left)
        start = np.maximum(left, low[:,None])
        stop = np.minimum(right, high[:,None])
        exp_area = r*np.exp(-np.maximum(start-low[:,None], 0)/r)*(-np.expm1(-np.maximum(stop-start, 0)/r))
        ramps = (flat+exp_area)/(right-left)
        p = np.column_stack([1-ramps[:,0], ramps[:,:-1]-ramps[:,1:], ramps[:,-1]])
        p = np.maximum(p, 0)
        p /= p.sum(axis=1)[:,None]
        # Power iteration at event epochs. Fast einsum avoids multithreaded
        # BLAS launch overhead on the many small matrix-vector products.
        mass = np.zeros(len(grid))
        mass[np.searchsorted(grid, min(r/(1-r), grid[-1]))] = 1.
        for _ in range(4000):
            new = np.einsum("i,ij->j", mass, p)
            if np.sum(np.abs(new-mass)) < 2e-10:
                mass = new
                break
            mass = new
        else:
            raise ValueError("Distribuição estacionária WARA∞ não convergiu.")
        # Conditional failure probability and expected truncated inter-event
        # duration. Residual survival beyond cumulative hazard increment 40
        # contributes negligibly; integrate time directly (not hazard).
        fail = -np.expm1(-np.maximum(cap-grid, 0))
        cut = np.minimum(duration, (grid+40)**(1/b)-age)
        nodes, weights = _quadrature()
        increment = np.maximum((age[:,None]+cut[:,None]*nodes)**b-grid[:,None], 0)
        mean = cut*np.einsum("ij,j->i", np.exp(-increment), weights)
        mean_time, prob = float(mass@mean), float(mass@fail)
        if not (math.isfinite(mean_time) and mean_time > 0 and 0 <= prob <= 1+1e-10):
            raise ValueError("Recompensas estacionárias WARA∞ inválidas.")
        return mean_time, min(1., prob)


def optimize_wara_cost(beta: float, eta: float, q: float, cp: float, cf: float) -> dict:
    """Compare fixed inter-intervention intervals, virtual-age limits and CM only.

    Grid search + bounded log-scale refinement; comparison is repeated on
    a finer grid. The chart shows the static policy and its own optimum,
    while the recommendation can be a different policy.
    """
    if not all(math.isfinite(x) and x > 0 for x in (beta, eta, cp, cf)) or cp >= cf:
        raise ValueError("WARA∞ exige beta, eta e custos positivos, com Cf > Cp.")
    if not 0 < q < 1:
        raise ValueError("WARA∞ com reparos imperfeitos exige q em (0,1).")
    coarse, fine = StationaryWara(beta,q,128), StationaryWara(beta,q,256)

    def solve(solver):
        mean, _ = solver.evaluate("run_to_failure")
        base = cf/mean
        lower = cp/base
        candidates = {}
        for kind in ("static", "failure_limit"):
            @lru_cache(maxsize=None)
            def cost(t):
                dt, pf = solver.evaluate(kind, t)
                return (cp+(cf-cp)*pf)/dt

            # For beta>1, the static tail is exponentially suppressed for
            # delta^beta>=40; for the age threshold use the stationary tail
            # of W plus an exponential increment. No user horizon involved.
            upper = (40 if kind == "static" else solver.tail+40)**(1/beta)
            best = (None, base)
            if beta > 1 and upper > lower:
                grid = np.geomspace(lower, upper, 32)
                values = [cost(float(t)) for t in grid]
                for i in range(1,len(grid)-1):
                    if values[i] <= min(values[i-1],values[i+1]) and values[i] < base:
                        res = minimize_scalar(lambda logt: cost(math.exp(logt)),
                            bounds=(math.log(grid[i-1]),math.log(grid[i+1])),
                            method="bounded", options={"xatol": 2e-5})
                        if res.success and res.fun < best[1]:
                            best = (math.exp(res.x), float(res.fun))
            candidates[kind] = best
        return mean, base, candidates

    low_mean, low_base, low_policies = solve(coarse)
    mean, base, policies = solve(fine)
    # Numerical discretization diagnostic; do not present as statistical CI.
    diffs = [abs(base-low_base)/base]
    for kind in policies:
        diffs.append(abs(policies[kind][1]-low_policies[kind][1])/policies[kind][1])
    if max(diffs) > .01:
        raise ValueError("Custo WARA∞ não estabilizou com refinamento da malha (1%).")
    static, limit = policies["static"], policies["failure_limit"]
    # Prefer the simpler static policy for differences smaller than the
    # observed numerical resolution; always require improvement over CM.
    tolerance = max(1e-5, 2*max(diffs))
    winner = min([("static", *static), ("failure_limit", *limit)],
                 key=lambda p: p[2])
    if static[0] is not None and static[1] <= winner[2]*(1+tolerance):
        winner = ("static", *static)
    if winner[2] >= base*(1-tolerance):
        winner = ("run_to_failure", None, base)
    kind, parameter, minimum = winner
    chart_end = 2*(static[0] or mean)
    chart_x = np.linspace(chart_end/100, chart_end, 51)
    if static[0] is not None:
        chart_x = np.unique(np.r_[chart_x, static[0]])
    curve = []
    for t in chart_x:
        dt, pf = fine.evaluate("static", float(t))
        curve.append({"interval": float(t*eta), "cost_rate": (cp+(cf-cp)*pf)/(dt*eta)})
    return {
        "preventive_cost": cp, "corrective_cost": cf,
        "method": "wara_infinity", "repair_effectiveness_q": q,
        "weibull_beta": beta, "weibull_eta": eta,
        "policy": "run_to_failure" if kind=="run_to_failure" else "preventive",
        "recommended_strategy": kind,
        "optimal_interval": parameter*eta if kind=="static" else None,
        "optimal_virtual_age": parameter*eta if kind=="failure_limit" else None,
        "static_interval": static[0]*eta if static[0] is not None else None,
        "static_cost_rate": static[1]/eta,
        "failure_limit_age": limit[0]*eta if limit[0] is not None else None,
        "failure_limit_cost_rate": limit[1]/eta,
        "mttf": mean*eta, "run_to_failure_rate": base/eta,
        "minimum_cost_rate": minimum/eta,
        "savings_percent": 100*(base-minimum)/base,
        "max_interval": float(chart_end*eta), "at_horizon_limit": False,
        "curve": curve, "grid_relative_difference": max(diffs),
        "method_note": (
            "Nguyen et al. (2016), WARA∞/Kijima II. Custo estacionário por hora de operação; "
            "mesmo q pós-CM e PM. Curva: política estática (contagem após cada intervenção). "
            "Limite de falha: PM por idade virtual, não intervalo cronológico. "
            "Empates na resolução numérica favorecem política estática. Sem tempos de parada, "
            "incerteza paramétrica ou otimização global do RBD."
        ),
    }
