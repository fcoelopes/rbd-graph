"""Parametric calibration of reliability's adjusted Anderson-Darling statistic."""
from functools import lru_cache
import math

import numpy as np
from scipy.special import ndtr

REPLICATES = 1000
ALPHA = 0.05
SEED = 20261230


def fitted_cdf(family, x):
    """Refit each complete sample (row) by MLE, then evaluate at its observations."""
    if family == "exponential":
        return -np.expm1(-x / x.mean(axis=1, keepdims=True))
    if family in ("normal", "lognormal"):
        y = np.log(x) if family == "lognormal" else x
        return ndtr((y - y.mean(axis=1, keepdims=True)) / y.std(axis=1, keepdims=True))
    if family != "weibull":
        raise ValueError(family)
    # Profile out eta. Solve 1/beta + mean(log x) - weighted_mean(log x) = 0.
    y = np.log(x)
    y -= y.max(axis=1, keepdims=True)
    mean = y.mean(axis=1, keepdims=True)
    beta = 1 / y.std(axis=1, keepdims=True)
    for _ in range(30):
        w = np.exp(beta * y)
        w /= w.sum(axis=1, keepdims=True)
        center = (w * y).sum(axis=1, keepdims=True)
        variance = (w * (y - center)**2).sum(axis=1, keepdims=True)
        step = (1 / beta + mean - center) / (1 / beta**2 + variance)
        beta = np.maximum(beta + step, beta / 2)
        if np.all(abs(step) <= 1e-10 * beta):
            break
    else:
        raise ArithmeticError("Weibull MLE")
    z = np.exp(beta * y)
    return -np.expm1(-z / z.mean(axis=1, keepdims=True))


@lru_cache(maxsize=128)
def reference(family, n):
    """Complete-data MLE fitted ranks are pivotal under location/scale
    (log-location/scale for Weibull and lognormal). Standard draws therefore
    reproduce the fitted-model bootstrap exactly in distribution.
    """
    from reliability.Probability_plotting import plotting_positions
    from reliability.Utils import anderson_darling

    rng = np.random.default_rng(SEED)
    _, ranks = plotting_positions(failures=np.arange(1, n + 1))
    stats = []
    batch = max(1, min(128, 100_000 // n))
    with np.errstate(divide="raise", invalid="raise", over="raise"):
        while len(stats) < REPLICATES:
            shape = (min(batch, REPLICATES - len(stats)), n)
            if family in ("weibull", "exponential"):
                draws = rng.exponential(size=shape)  # Weibull(1,1)
            else:
                draws = rng.standard_normal(shape)
                if family == "lognormal":
                    draws = np.exp(draws)
            for cdf in fitted_cdf(family, draws):
                stats.append(anderson_darling(cdf, ranks))
    if not np.isfinite(stats).all():
        raise ArithmeticError("AD*")
    return np.array(stats)


def diagnose(family, observed, failures, suspended, mle=True):
    """Family-specific diagnostic, not a test of the AICc selection procedure."""
    def inconclusive(reason):
        return dict(ad_warn=False, ad_reason=reason, ad_p=None, ad_replicates=0)

    if suspended:
        return inconclusive("Mecanismo de censura desconhecido")
    if len(failures) < 4 or len(set(failures)) < 2:
        return inconclusive("Dados insuficientes")
    if not mle or not math.isfinite(observed):
        return inconclusive("MLE ou AD* indisponível")
    try:
        simulated = reference(family, len(failures))
    except (ArithmeticError, ValueError):
        return inconclusive("Falha na calibração")
    p = (1 + int(np.count_nonzero(simulated >= observed))) / (1 + REPLICATES)
    return dict(ad_warn=p < ALPHA, ad_reason=None, ad_p=p, ad_replicates=REPLICATES)
