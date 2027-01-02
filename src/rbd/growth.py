"""Power-law process on operating time. Conditional on N(T), interior
epochs divided by T are order statistics from a power distribution.
At failure termination remove the deterministic endpoint before testing.
"""
from functools import lru_cache
import math
from typing import Literal
from pydantic import BaseModel, Field
from scipy.optimize import minimize_scalar
from scipy.special import logsumexp

import numpy as np
from scipy.stats import chi2, norm
from rbd.crow_inference import trend_and_fit


def _cvm(log_ratios):
    m = log_ratios.shape[-1]
    # Re-estimate the exponent in every replicate, including the observed one.
    u = np.exp(-log_ratios / log_ratios.mean(axis=-1, keepdims=True))
    return 1 / (12 * m) + ((u - (np.arange(m) + .5) / m) ** 2).sum(axis=-1)


@lru_cache(maxsize=64)
def _reference(m):
    sample = np.random.default_rng(620).exponential(size=(999, m))
    sample.sort(axis=1)
    return _cvm(sample[:, ::-1])


def diagnostics(block, tail):
    events = np.cumsum(block.ttf)
    n, T, beta = len(events), block.exposure, block.model.beta
    m = n - int(block.observation_end is None)
    logs = np.log(T / events[:m])
    pivot = 2 * logs.sum()
    p = 2 * min(chi2.cdf(pivot, 2*m), chi2.sf(pivot, 2*m))
    corrected = (m - 1) * beta / n if m > 1 else None
    w = goodness = None
    if 3 <= m <= 2000:
        w = float(_cvm(logs))
        goodness = float((1 + np.count_nonzero(_reference(m) >= w)) / 1000)

    # Log-scale pointwise Fisher limits, parameterized by Λ(T) and beta.
    z = norm.isf(tail)
    def series(x, y, derivative):
        width = z * math.hypot(1, derivative) / math.sqrt(n)
        return [float(x), float(y), math.exp(max(-700, math.log(y) - width)),
                math.exp(min(700, math.log(y) + width))]

    curves = {key: [] for key in ('count','rate','current','mtbf','local','duane')}
    # Stop the observed portion exactly at T. The forecast is conditional on
    # continuation of the same process, with no change in corrective actions.
    for x in np.linspace(max(events[0] / 2, T / 1000), T, 80):
        d = beta * math.log(x / T)
        count = n * math.exp(max(d, -300))
        rate = count / x
        curves['count'].append(series(x, count, d))
        curves['rate'].append(series(x, rate, d))
        curves['current'].append(series(x, beta * rate, d+1))
        curves['mtbf'].append(series(x, 1/rate, d))
        curves['local'].append(series(x, 1/(beta*rate), d+1))
        curves['duane'].append(series(x, 1/rate, d))
    forecast = []
    for step in range(41):
        delta = T * step / 80
        if block.frozen:
            forecast.append([delta, n*beta*delta/T])
            continue
        exponent = beta * math.log1p(delta / T)
        if exponent > 600:
            break
        forecast.append([delta, n * math.expm1(exponent)])
    increments = np.diff(np.r_[0., n * (events/T)**beta])
    stride = max(1, math.ceil(n/500))
    return dict(**trend_and_fit(events[:m], T, corrected), handbook_stat=float(pivot),
                handbook_df=2*m, beta_mle=beta, beta_corrected=corrected,
                lambda_corrected=n/T**corrected if corrected and corrected*math.log(T)<700 else None,
                duane=1-beta, cumulative_rate=n/T, cumulative_mtbf=T/n,
                trend_p=float(p), cvm=w, cvm_p=goodness, interior=m,
                forecast=forecast, curves=curves, observations=[[i+1,float(events[i]),float(increments[i])]
                                            for i in range(0,n,stride)], stride=stride)




class GrowthSample(BaseModel):
    """Fixed-time independent histories or non-overlapping grouped counts."""
    mode: Literal["grouped", "multiple"]
    rows: list[list[float]] = Field(min_length=1, max_length=5000)


def pooled_fit(sample: GrowthSample):
    """Profile λ from the Poisson likelihood. Each history starts at age zero."""
    rows = sample.rows
    if any(not row or any(not math.isfinite(v) or v < 0 for v in row) for row in rows):
        raise ValueError("Dados inválidos.")
    grouped = sample.mode == "grouped"
    if grouped:
        if any(len(r) != 2 or not r[1].is_integer() for r in rows):
            raise ValueError("Informe fim do intervalo e contagem inteira.")
        ends, counts = np.asarray(rows).T
        if ends[0] <= 0 or np.any(np.diff(ends) <= 0):
            raise ValueError("Fins de intervalo devem ser positivos e crescentes.")
        n = float(counts.sum())
        scale = ends[-1]
        logs = np.log(ends / scale)

        def objective(b):
            ln_mass = b * logs
            ln_mass[1:] += np.log(-np.expm1(b * np.diff(logs) * -1))
            return -float(counts @ ln_mass)

        def denominator(b):
            return b * math.log(scale)
    else:
        for end, *events in rows:
            if end <= 0 or (events and (events[0] <= 0 or events[-1] > end or
                                        any(x >= y for x,y in zip(events, events[1:])))):
                raise ValueError("Verifique exposição e ordem dos eventos de cada sistema.")
        ends = np.log([r[0] for r in rows])
        n = sum(len(r)-1 for r in rows)
        total = sum(math.log(t) for r in rows for t in r[1:])

        def denominator(b):
            return float(logsumexp(b * ends))

        def objective(b):
            return n * (denominator(b) - math.log(b)) - b * total

    if n < 2 or (grouped and len(rows) < 2):
        raise ValueError("Ajuste exige duas falhas e, para dados agrupados, dois intervalos.")
    result = minimize_scalar(objective, bounds=(1e-5, 100), method="bounded",
                             options={"xatol":1e-10})
    b = float(result.x)
    if not result.success or not 1.01e-5 < b < 99.9999 or abs(denominator(b)) > 680:
        raise ValueError("Sem máximo interior identificável no intervalo de β (0,00001 a 100).")
    return dict(beta=b, lambda_=n*math.exp(-denominator(b)), events=int(n))
