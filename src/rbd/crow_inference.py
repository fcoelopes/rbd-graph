"""Crow-AMSAA individual failures, on the MLE scale.

References: ReliaSoft, Crow-AMSAA Confidence Bounds (Instantaneous MTBF)
and Crow-AMSAA (NHPP), Critical Values. Rausand & Høyland §7.4.5.
"""
from functools import lru_cache
import math

import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq
from scipy.special import gammaincc, gammaln, i1e, logsumexp
from scipy.stats import norm


@lru_cache(maxsize=512)
def mtbf_factors(n: int, fixed: bool, tail: float) -> tuple[float, float]:
    """Invert Crow's conditional pivots for MTBF(T) / estimated MTBF(T)."""
    if n < 2 or not 0 < tail < .5:
        raise ValueError("Exigem-se duas falhas e probabilidade de cauda entre 0 e 0,5.")
    if fixed:
        # Conditional count given sum(log(T/t_i)). For a discrete count
        # invert P(N <= n) and P(N <= n-1) for opposite tails.
        j = np.arange(1, n + 1, dtype=float)
        weights = gammaln(j) + gammaln(j + 1)

        def pivot(log_factor, k):
            x = 2*n*math.exp(-log_factor/2)
            terms = (2*j[:k]-1)*math.log(x/2) - weights[:k]
            return math.exp(logsumexp(terms) - x - math.log(i1e(x)))
    else:
        # G(mu|n) = P(XY >= mu), X ~ Gamma(n-1), Y ~ Gamma(n).
        # Integrate in standardized log X so the peak stays near zero.
        a = n - 1
        scale = math.sqrt(a)
        constant = a*math.log(a) - a - gammaln(a) - math.log(scale)

        def pivot(log_factor, k):
            mu = n*n*math.exp(-log_factor)
            def density(z):
                u = z/scale
                return math.exp(constant+a*(u-math.expm1(u))) * gammaincc(n, mu/(a*math.exp(u)))
            return quad(density, -40, 12, points=[-8, 0, 8], epsabs=2e-12)[0]

    def factor(p, k):
        return math.exp(brentq(lambda log_c: pivot(log_c, k)-p, -20, 40))
    return factor(tail, n), factor(1-tail, n-1)


# Columns are sample size and upper critical values at the five stated levels.
LEVELS = (.20, .15, .10, .05, .01)
_CRITICAL = np.array([
    [2, 0.138, 0.149, 0.162, 0.175, 0.186],
    [3, 0.121, 0.135, 0.154, 0.184, 0.23],
    [4, 0.121, 0.134, 0.155, 0.191, 0.28],
    [5, 0.121, 0.137, 0.16, 0.199, 0.3],
    [6, 0.123, 0.139, 0.162, 0.204, 0.31],
    [7, 0.124, 0.14, 0.165, 0.208, 0.32],
    [8, 0.124, 0.141, 0.165, 0.21, 0.32],
    [9, 0.125, 0.142, 0.167, 0.212, 0.32],
    [10, 0.125, 0.142, 0.167, 0.212, 0.32],
    [11, 0.126, 0.143, 0.169, 0.214, 0.32],
    [12, 0.126, 0.144, 0.169, 0.214, 0.32],
    [13, 0.126, 0.144, 0.169, 0.214, 0.33],
    [14, 0.126, 0.144, 0.169, 0.214, 0.33],
    [15, 0.126, 0.144, 0.169, 0.215, 0.33],
    [16, 0.127, 0.145, 0.171, 0.216, 0.33],
    [17, 0.127, 0.145, 0.171, 0.217, 0.33],
    [18, 0.127, 0.146, 0.171, 0.217, 0.33],
    [19, 0.127, 0.146, 0.171, 0.217, 0.33],
    [20, 0.128, 0.146, 0.172, 0.217, 0.33],
    [30, 0.128, 0.146, 0.172, 0.218, 0.33],
    [60, 0.128, 0.147, 0.173, 0.22, 0.33],
    [100, 0.129, 0.147, 0.173, 0.22, 0.34],
])


def trend_and_fit(events, exposure, corrected):
    """Interior event epochs only. A time-terminated sample includes all events."""
    m = len(events)
    laplace = math.sqrt(12*m)*(float(np.mean(events/exposure))-.5)
    statistic = None
    critical = {}
    if corrected is not None:
        ranks = (np.arange(m)+.5)/m
        statistic = float(1/(12*m) + np.square((events/exposure)**corrected-ranks).sum())
        if 2 <= m <= 100:
            for col, alpha in enumerate(LEVELS, start=1):
                critical[str(alpha)] = float(np.interp(m, _CRITICAL[:,0], _CRITICAL[:,col]))
    return dict(laplace_z=laplace, laplace_p=float(2*norm.sf(abs(laplace))),
                cvm_crow=statistic, cvm_critical=critical,
                cvm_interpolated=bool(critical and m not in _CRITICAL[:,0]))
