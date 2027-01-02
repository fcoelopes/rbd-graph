"""Independent RGA studies on cumulative operating hours. No changes to the RBD."""
import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat
from scipy.optimize import minimize_scalar
from scipy.stats import linregress

from rbd.crow_inference import mtbf_factors


class Study(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    events: list[FiniteFloat] = Field(min_length=2, max_length=100000)
    end: float | None = Field(default=None, gt=0)
    mode: Literal["goal", "duane", "slope", "gaps"]
    target: float | None = Field(default=None, gt=0)
    confidence: float = Field(default=.9, ge=.6, le=.999)
    frozen: bool = False
    change: float | None = Field(default=None, gt=0)
    gaps: list[tuple[FiniteFloat, FiniteFloat]] = Field(default_factory=list, max_length=100)


def _model(beta, total, end):
    if not math.isfinite(beta) or beta <= 0:
        raise ValueError("Não foi possível identificar a inclinação.")
    scale = math.exp(math.log(total) - beta*math.log(end))
    if scale <= 0 or not math.isfinite(scale):
        raise ValueError("Escala fora da faixa numérica. Revise as horas.")
    return dict(beta=beta, scale=scale, mtbf=end/(total*beta), count=total)


def _fit(times, end):
    denom = float((math.log(end)-np.log(times)).sum())
    if times[0] >= end or denom <= 0:
        raise ValueError("Informe ao menos uma falha anterior ao encerramento.")
    return _model(len(times)/denom, len(times), end)


def _goal(study, model, end):
    if study.target is None:
        raise ValueError("Informe a meta de MTBF instantâneo.")
    lower = model["mtbf"]*mtbf_factors(len(study.events), study.end is not None,
                                      1-study.confidence)[0]
    target = study.target
    # A projected point crossing is not a future statistical demonstration.
    crossing = None
    status = "unreachable"
    if target <= model["mtbf"]:
        crossing, status = end, "met"
    elif not study.frozen and model["beta"] < 1:
        log_time = math.log(end) + (math.log(target)-math.log(model["mtbf"]))/(1-model["beta"])
        if log_time < 700:
            crossing, status = math.exp(log_time), "projected"
        else:
            status = "overflow"
    return dict(lower=lower, demonstrated=lower >= target, target=target,
                crossing=crossing, remaining=None if crossing is None else crossing-end,
                status=status, frozen=study.frozen)


def _duane(times, end):
    # Group exact ties before regressing empirical cumulative MTBF on time.
    t, counts = np.unique(times, return_counts=True)
    if len(t) < 2:
        raise ValueError("Duane exige pelo menos dois tempos distintos.")
    mtbf = t/np.cumsum(counts)
    fit = linregress(np.log(t), np.log(mtbf))
    alpha, b = float(fit.slope), math.exp(fit.intercept)
    cumulative = math.exp(fit.intercept + alpha*math.log(end))
    indices = np.unique(np.linspace(0, len(t)-1, min(500,len(t)), dtype=int))
    return dict(alpha=alpha, b=b, r2=float(fit.rvalue**2) if np.ptp(mtbf) else None,
                cumulative=cumulative, instantaneous=cumulative/(1-alpha) if alpha < 1 else None,
                points=np.column_stack((t[indices], mtbf[indices])).tolist())


def _slope(times, end, change):
    if change is None or change >= end:
        raise ValueError("A mudança deve estar entre zero e o fim da observação.")
    n1 = int(np.searchsorted(times, change, side="right"))
    n2 = len(times)-n1
    if min(n1,n2) < 2:
        raise ValueError("Mantenha pelo menos duas falhas em cada segmento.")
    first = _fit(times[:n1], change)
    # Multiple MLE: retain the first count at the intervention, without
    # resetting the clock or subtracting n1 from the final normalization.
    denom = n1*math.log(end/change) + float(np.log(end/times[n1:]).sum())
    second = _model(n2/denom, len(times), end)
    return dict(change=change, before=first, after=second, n1=n1, n2=n2)


def _gaps(times, end, gaps, fixed):
    if not gaps:
        raise ValueError("Informe ao menos uma lacuna.")
    windows = []
    start = 0.
    retained = np.ones(len(times), dtype=bool)
    for left, right in sorted(gaps):
        if left < start or left >= right or right > end:
            raise ValueError("Revise os limites e as sobreposições das lacunas.")
        if not fixed and right == end:
            raise ValueError("A falha terminal deve ser observada. Use encerramento por tempo.")
        if start < left:
            windows.append((start/end, left/end))
        retained &= ~((times > left) & (times <= right))
        start = right
    if start < end:
        windows.append((start/end, 1.))
    observed = times[retained]
    n = len(observed)
    if n < 2:
        raise ValueError("Mantenha ao menos duas falhas fora das lacunas.")
    logs = float((np.log(observed)-math.log(end)).sum())

    def interval_mass(a, b, beta):
        return b**beta * (-math.expm1(beta*math.log(a/b)) if a else 1.)

    def mass(beta):
        return math.fsum(interval_mass(a,b,beta) for a,b in windows)

    def objective(beta):
        exposure = mass(beta)
        return n*(math.log(exposure)-math.log(beta)) - beta*logs if exposure > 0 else math.inf

    fit = minimize_scalar(objective, bounds=(1e-5,100.), method="bounded",
                          options={"xatol": 1e-10})
    if not fit.success or not 1.01e-5 < fit.x < 99.999:
        raise ValueError("Ajuste no limite numérico. Revise as janelas observadas.")
    total = n/mass(float(fit.x))
    missing = [dict(start=a, end=b, expected=total*interval_mass(a/end,b/end,fit.x))
               for a,b in sorted(gaps)]
    return dict(model=_model(float(fit.x), total, end), retained=n, excluded=len(times)-n,
                missing=missing, observed_hours=end-math.fsum(b-a for a,b in gaps))


def analyze(study: Study):
    times = np.asarray(study.events)
    end = study.end or float(times[-1])
    if times[-1] > end and math.isclose(times[-1], end, rel_tol=1e-12):
        times[times > end] = end
    if times[0] <= 0 or np.any(np.diff(times)<0) or times[-1] > end:
        raise ValueError("Use tempos acumulados positivos, em ordem, até a exposição final.")
    if study.mode != "gaps" and study.gaps:
        raise ValueError("Use a análise de lacunas para históricos incompletos.")
    model = _fit(times, end)
    if study.mode == "goal":
        result = _goal(study, model, end)
    elif study.mode == "duane":
        result = _duane(times, end)
    elif study.mode == "slope":
        result = _slope(times, end, study.change)
    else:
        result = _gaps(times, end, study.gaps, study.end is not None)
    return dict(mode=study.mode, end=end, n=len(times), baseline=model, result=result)
