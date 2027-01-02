"""Crow Extended for individual failure times in a single test phase.

ReliaSoft, Crow Extended, Estimation of the Model and Test-Fix-Find-Test.
All rates use the same operational clock. No projection is written to the RBD.
"""
from collections import defaultdict
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ModeId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Mode(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    code: ModeId
    kind: Literal["A", "BC", "BD"]
    action: str = Field(default="", max_length=300)
    fef: float | None = Field(default=None, ge=0, le=1)


class ExtendedStudy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    events: list[Annotated[float, Field(gt=0)]] = Field(min_length=2, max_length=100000)
    codes: list[ModeId] = Field(min_length=2, max_length=100000)
    modes: list[Mode] = Field(min_length=1, max_length=10000)
    end: float | None = Field(default=None, gt=0)
    estimator: Literal["corrected", "mle"] = "corrected"


def _beta(times, end, terminal, corrected):
    numerator = len(times) - (1 + int(terminal) if corrected else 0)
    denominator = math.fsum(math.log(end)-math.log(t) for t in times)
    if numerator <= 0 or denominator <= 0:
        return None
    return numerator / denominator


def analyze_extended(study: ExtendedStudy):
    times = study.events
    end = study.end or times[-1]
    terminal = study.end is None
    if len(times) != len(study.codes):
        raise ValueError("Associe um código de modo a cada falha.")
    if any(a > b for a,b in zip(times,times[1:])) or times[-1] > end:
        raise ValueError("Ordene os TTE e confira a exposição final.")
    catalog = {m.code:m for m in study.modes}
    if len(catalog) != len(study.modes) or set(catalog) != set(study.codes):
        raise ValueError("Cadastre cada modo observado uma única vez, sem modos extras.")
    groups = defaultdict(list)
    for code, time in zip(study.codes, times):
        groups[code].append(time)
    counts = dict(A=0, BC=0, BD=0)
    details, first, factors = [], [], []
    for code, occurrences in groups.items():
        mode = catalog[code]
        if (mode.kind == "BD") != (mode.fef is not None):
            raise ValueError(f"{code}: informe FEF de 0 a 1 somente para BD.")
        n = len(occurrences)
        counts[mode.kind] += n
        if mode.kind == "BD":
            first.append(occurrences[0])
            factors.append(mode.fef)
        details.append(dict(**mode.model_dump(), first=occurrences[0], events=n,
                            reduction=n*(mode.fef or 0)/end))

    # Without corrective actions during the test the demonstrated process is HPP.
    mixed = bool(counts["BC"])
    beta = _beta(times, end, terminal, study.estimator=="corrected") if mixed else 1.
    if beta is None:
        raise ValueError("Dados insuficientes para o β global. Revise o encerramento ou use MLE.")
    demonstrated = len(times)*beta/end
    removed = math.fsum(row["reduction"] for row in details)
    potential = demonstrated - removed
    mean = math.fsum(factors)/len(factors) if factors else None
    discovery_beta = None
    unseen = 0.
    warnings = []
    if first:
        # Only a first occurrence ending the test terminates the discovery sample.
        last_new = terminal and groups[study.codes[-1]][0] == end
        discovery_beta = _beta(first, end, last_new, True)
        if discovery_beta is None:
            raise ValueError("Para estimar descobertas, use ao menos dois modos BD distintos "
                             "ou três se uma descoberta encerrar o ensaio.")
        unseen = len(first)*discovery_beta/end
        if discovery_beta >= 1:
            warnings.append("β de descoberta ≥ 1. Os dados não sustentam queda na descoberta de modos BD.")
    penalty = (mean or 0)*unseen
    projected = potential + penalty
    if not all(math.isfinite(v) for v in (demonstrated, removed, projected, unseen)) or demonstrated <= 0:
        raise ValueError("Escala numérica inválida. Revise a exposição.")
    if potential <= 0:
        warnings.append("Intensidade potencial não positiva. Revise os fatores e a hipótese de crescimento.")
    if projected > demonstrated:
        warnings.append("O modelo projeta piora. Revise o histórico e a classificação dos modos.")
    if projected <= 0:
        warnings.append("Projeção sem intensidade positiva. MTBF projetado indisponível.")
    return dict(end=end, counts=counts, modes=details, estimator=study.estimator if mixed else "hpp",
                beta=beta, bd_unique=len(first), bd_beta=discovery_beta, mean_fef=mean,
                discovery_rate=unseen, removed_rate=removed, unseen_adjustment=penalty,
                demonstrated_rate=demonstrated, demonstrated_mtbf=1/demonstrated,
                projected_rate=projected if projected>0 else None,
                projected_mtbf=1/projected if projected>0 else None,
                potential_rate=potential if potential>0 else None,
                potential_mtbf=1/potential if potential>0 else None,
                gain_percent=100*math.expm1(math.log(demonstrated)-math.log(projected)) if projected>0 else None,
                warnings=warnings)
