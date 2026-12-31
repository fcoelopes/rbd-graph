"""Continuous bee search for Abdullah et al. (2021), equations 2.1 and 4.1."""
from typing import Literal

import numpy as np
from pydantic import Field
from scipy.optimize import minimize
from scipy.special import logsumexp

from rbd.bco import Inputs, block_inputs, evaluator
from rbd.models import Distribution


class Improvement(Inputs):
    mode: Literal["continuous"]
    hours: float = Field(gt=0, le=1e12)
    target: float = Field(gt=0, le=1)
    seed: int = Field(default=42, ge=0, le=2**32-1)
    scale: Literal["relative", "ci"] = "relative"


def improve(raw, request, blocks):
    if not 1 <= len(blocks) <= 100:
        raise ValueError("Use entre 1 e 100 ativos.")
    rows = block_inputs(blocks)
    for row in rows:
        if row.get("error"):
            raise ValueError(f"{row['name']}: {row['error']}")
        row["reference"] = float(Distribution(row["model"], row["params"], 0).R(request.hours))
    return solve(raw, request, rows)


def solve(raw, request, rows):
    evaluate = evaluator(raw, [b["name"] for b in rows])
    for b in rows:
        if b.get("feasibility") is None or not 0 <= b["feasibility"] < 1:
            raise ValueError(f"{b['name']}: Feasibility deve estar em [0,1).")
        if b.get("r_max") is None or not 0 < b["r_max"] <= 1:
            raise ValueError(f"{b['name']}: R Max deve estar em (0,1].")
        if request.scale == "ci" and not (b.get("catalog", {}).get("ci_scale") or 0) > 0:
            raise ValueError(f"{b['name']}: informe a escala de melhoria positiva ou use custo relativo.")
    base = np.array([b["reference"] for b in rows], dtype=float)
    limits = np.array([b["r_max"] for b in rows])
    # Existing performance is never reduced if a saved limit is below reference.
    span = np.maximum(limits - base, 0)
    active = np.flatnonzero(span > 0)
    weights = np.array([b["catalog"]["ci_scale"] if request.scale == "ci" else 1. for b in rows])
    difficulty = 1 - np.array([b["feasibility"] for b in rows])[active]
    target = request.target
    initial, ceiling = map(float, evaluate(np.stack([base, base + span])))
    result = dict(initial=initial, maximum=ceiling, inputs=rows, seed=request.seed,
                  scale=request.scale, mode="continuous", plan=[])
    if initial >= target:
        return dict(result, method="baseline", achieved=initial, cost=0.)
    if ceiling <= target or not len(active):
        return dict(result, method="infeasible")

    # x is the fraction of the available margin assigned to each active block.
    def levels(x):
        r = np.broadcast_to(base, (len(x), len(base))).copy()
        r[:, active] += span[active] * x
        return r

    def reliability(x):
        return evaluate(levels(x))

    # Log of the weighted total keeps ranking stable near the singularity.
    log_weights = np.log(weights[active])
    def score(x):
        return logsumexp(log_weights + difficulty*x/(1-x), axis=-1)

    upper = 1 - 1e-12
    n = len(active)
    def project(x, iterations):
        # Interpolate between two ordered portfolios bracketing the target.
        ok = reliability(x)[:, None] >= target
        lo, hi = np.where(ok, 0., x), np.where(ok, x, upper)
        for _ in range(iterations):
            mid = (lo + hi) / 2
            ok = reliability(mid)[:, None] >= target
            lo, hi = np.where(ok, lo, mid), np.where(ok, mid, hi)
        return hi

    rng = np.random.default_rng(request.seed)
    bees = rng.random((40, n))
    bees[0] = 0
    bees = project(bees, 32)
    for step in range(50):
        # Recruit from elite solutions, perturb a coordinate and add scouts.
        elite = bees[np.argsort(score(bees))[:10]]
        recruits = elite[rng.integers(10, size=26)].copy()
        idx = np.arange(26), rng.integers(n, size=26)
        recruits[idx] += rng.normal(size=26) * .4 * .88**step
        trials = np.vstack([np.clip(recruits, 0, upper), rng.random((4, n))])
        bees = np.vstack([elite, project(trials, 17)])
    best = project(bees[[np.argmin(score(bees))]], 48)[0]
    # Local polishing on a nonconvex constraint, no global certificate.
    local = minimize(score, best, method="SLSQP", bounds=[(0., upper)]*n,
                     constraints=dict(type="ineq", fun=lambda x: reliability(x[None])[0]-target),
                     options=dict(ftol=1e-11, maxiter=100))
    if np.isfinite(local.x).all():
        candidate = project(np.clip(local.x[None], 0, upper), 48)[0]
        if score(candidate) < score(best):
            best = candidate
    after = levels(best[None])[0]
    achieved = float(evaluate(after[None])[0])
    if achieved < target or np.any(after[active] >= limits[active]) or score(best) > 700:
        raise ValueError("Meta próxima demais do limite numérico. Reduza a meta ou revise R Max.")
    costs = np.zeros(len(rows))
    costs[active] = weights[active] * np.expm1(difficulty*best/(1-best))
    for i, b in enumerate(rows):
        result["plan"].append(dict(name=b["name"], before=float(base[i]), after=float(after[i]),
                                   action="Sem margem" if not span[i] else
                                   ("Melhorar" if after[i] > base[i] else "Manter"),
                                   cost=float(costs[i])))
    return dict(result, method="continuous", achieved=achieved, cost=float(costs.sum()))
