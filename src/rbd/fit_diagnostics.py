"""Read-only model comparison using the same lifetime fitting as the RBD."""
import math
from collections import Counter

import numpy as np

from rbd.engine import fit_best
from rbd.models import Distribution


def empirical_cdf(failures, censored):
    """Kaplan–Meier complement, counting failures before withdrawals at ties."""
    failed, withdrawn = Counter(failures), Counter(censored)
    at_risk = len(failures) + len(censored)
    survival = 1.0
    points = [(0.0, 0.0)]
    for time in sorted(failed.keys() | withdrawn.keys()):
        events = failed[time]
        if events:
            survival *= 1 - events / at_risk
        points.append((float(time), 1 - survival))
        at_risk -= events + withdrawn[time]
    return points


def lifetime_diagnostics(failures, censored=None, selected_distribution=None, *, has_prior=False):
    censored = list(censored or [])
    failures = list(failures)
    if len(failures) < 2 or any(not math.isfinite(t) or t <= 0 for t in failures + censored):
        raise ValueError("Informe ao menos dois TTFs positivos e finitos para o ajuste.")
    _, table, _ = fit_best(failures, censored)
    best = table[0].dist_type
    available = {r.dist_type for r in table}
    selected = selected_distribution if selected_distribution is not None else best
    times = np.linspace(0, max(failures + censored), 161)
    candidates = []
    for row in table:
        model = Distribution(row.dist_type, row.params, row.aicc)
        item = row.model_dump()
        item.update(
            selected=row.dist_type == selected,
            delta_aicc=row.aicc - table[0].aicc,
            curve=[[float(t), float(1 - model.R(float(t)))] for t in times],
        )
        if not math.isfinite(item["ad"]):
            item["ad"] = None
        candidates.append(item)
    return dict(
        failures=len(failures), suspensions=len(censored), significance=0.05,
        selected_distribution=selected_distribution, recommended_distribution=best,
        selected_available=selected in available, has_prior=has_prior,
        candidates=candidates, empirical=empirical_cdf(failures, censored),
        unavailable=[f for f in ("weibull", "exponential", "normal", "lognormal") if f not in available],
    )
