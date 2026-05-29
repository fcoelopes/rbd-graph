"""
models.py — Dataclasses internas e Pydantic models (request/response)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator
from scipy.stats import norm as _norm


# ─────────────────────────────────────────────────────────────────────────────
# DISTRIBUIÇÃO — não reparável (interna)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Distribution:
    dist_type: str
    params: dict
    aicc: float

    def R(self, t: float) -> float:
        if t <= 0:
            return 1.0
        p = self.params
        match self.dist_type:
            case "weibull":
                return math.exp(-((t / p["eta"]) ** p["beta"]))
            case "exponential":
                return math.exp(-p["lambda_"] * t)
            case "normal":
                return 1.0 - _norm.cdf((t - p["mu"]) / p["sigma"])
            case "lognormal":
                return 1.0 - _norm.cdf((math.log(t) - p["mu_ln"]) / p["sigma_ln"])
        raise ValueError(f"Distribuição desconhecida: {self.dist_type}")

    def __str__(self) -> str:
        p = self.params
        match self.dist_type:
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
# CROW-AMSAA — reparável (interno)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class CrowAMSAA:
    """
    Modelo NHPP Power Law (Crow-AMSAA).
    Intensidade: ρ(t) = λβ t^(β-1)
    Número esperado de falhas até t: E[N(t)] = λ t^β
    """
    lambda_: float   # parâmetro de escala (> 0)
    beta:    float   # parâmetro de forma
                     # β < 1 → melhoria (RGA)
                     # β = 1 → processo estável (HPP)
                     # β > 1 → deterioração

    def intensity(self, t: float) -> float:
        """Taxa de falha instantânea ρ(t) = λβ t^(β-1)"""
        if t <= 0:
            return 0.0
        return self.lambda_ * self.beta * (t ** (self.beta - 1))

    def expected_failures(self, t: float) -> float:
        """Número esperado de falhas até t: E[N(t)] = λ t^β"""
        if t <= 0:
            return 0.0
        return self.lambda_ * (t ** self.beta)

    def mttf_at(self, t: float) -> float:
        """MTTF condicional em t: 1/ρ(t)"""
        rho = self.intensity(t)
        return 1.0 / rho if rho > 0 else float("inf")

    @property
    def trend(self) -> str:
        if self.beta < 0.95:
            return "melhoria"
        if self.beta > 1.05:
            return "deterioração"
        return "estável"

    def __str__(self) -> str:
        return f"Crow-AMSAA(λ={self.lambda_:.6g}, β={self.beta:.4f}) [{self.trend}]"


# ─────────────────────────────────────────────────────────────────────────────
# PYDANTIC — REQUEST MODELS
# ─────────────────────────────────────────────────────────────────────────────

class SystemCreate(BaseModel):
    name: str


class BlockCreate(BaseModel):
    name:         str
    ttf:          list[float] = []
    repairable:   bool        = False
    repair_times: list[float] = []
    feasibility:  float       = 0.5
    r_max:        float       = 1.0

    @field_validator("feasibility")
    @classmethod
    def feasibility_range(cls, v: float) -> float:
        if not 0.0 <= v < 1.0:
            raise ValueError("feasibility deve estar em [0, 1).")
        return v

    @field_validator("r_max")
    @classmethod
    def r_max_range(cls, v: float) -> float:
        if not 0.0 < v <= 1.0:
            raise ValueError("r_max deve estar em (0, 1].")
        return v

    @field_validator("ttf")
    @classmethod
    def ttf_valid(cls, v: list[float]) -> list[float]:
        if v and len(v) < 2:
            raise ValueError("Mínimo 2 TTFs para ajuste.")
        if any(x <= 0 for x in v):
            raise ValueError("Todos os TTFs devem ser > 0.")
        return v

    @field_validator("repair_times")
    @classmethod
    def repair_times_valid(cls, v: list[float]) -> list[float]:
        if any(x <= 0 for x in v):
            raise ValueError("Todos os tempos de reparo devem ser > 0.")
        return v

    @model_validator(mode="after")
    def repair_times_required_if_repairable(self) -> "BlockCreate":
        if self.repairable and len(self.repair_times) < 2:
            raise ValueError("Blocos reparáveis precisam de ao menos 2 repair_times.")
        return self


class GateCreate(BaseModel):
    name: str
    type: Literal["series", "parallel", "koon"]
    k:    int = 1

    @field_validator("k")
    @classmethod
    def k_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("k deve ser >= 1.")
        return v


class BlockConnectRequest(BaseModel):
    gate: str


class GateConnectRequest(BaseModel):
    target:      str
    target_type: Literal["gate", "system"]


class FailureModeCreate(BaseModel):
    name: str
    ttf:  list[float]


class FailureModeAppend(BaseModel):
    ttf: list[float]

    @field_validator("ttf")
    @classmethod
    def ttf_valid(cls, v: list[float]) -> list[float]:
        if not v:
            raise ValueError("Informe ao menos 1 TTF para acrescentar.")
        if any(x <= 0 for x in v):
            raise ValueError("Todos os TTFs devem ser > 0.")
        return v

    @field_validator("ttf")
    @classmethod
    def ttf_valid(cls, v: list[float]) -> list[float]:
        if len(v) < 2:
            raise ValueError("Mínimo 2 TTFs para ajuste.")
        if any(x <= 0 for x in v):
            raise ValueError("Todos os TTFs devem ser > 0.")
        return v


# ─────────────────────────────────────────────────────────────────────────────
# PYDANTIC — RESPONSE MODELS
# ─────────────────────────────────────────────────────────────────────────────

class SystemResponse(BaseModel):
    name: str


class BlockResponse(BaseModel):
    name:         str
    ttf:          list[float]
    repairable:   bool
    repair_times: list[float]
    feasibility:  float
    r_max:        float
    system:       str


class GateResponse(BaseModel):
    name:   str
    type:   str
    k:      int
    system: str


class FailureModeResponse(BaseModel):
    name:  str
    ttf:   list[float]
    block: str
    system: str


class FailureModeCalcResult(BaseModel):
    name:       str
    dist:       str
    R_t:        float
    aicc_table: list[AICcEntry]
    ad_warn:    bool


class AICcEntry(BaseModel):
    dist_type: str
    aicc:      float
    ad:        float         # estatística Anderson-Darling
    ad_warn:   bool          # True se AD indica ajuste questionável
    selected:  bool


# ── Resultado por bloco não reparável ────────────────────────────────────────

class BlockMetrics(BaseModel):
    mttf:                    float
    bx_life:                 float
    bx:                      float
    hazard_t:                float
    birnbaum_importance:     float
    criticality_importance:  float
    R_equipamento:           float = 0.0
    R_sistema:               float = 0.0


class BlockCalcResult(BaseModel):
    name:          str
    repairable:    bool = False
    dist:          str
    R_t:           float
    aicc_table:    list[AICcEntry]
    ad_warn:       bool
    metrics:       BlockMetrics
    failure_modes: list["FailureModeCalcResult"] = []


# ── Distribuição de reparo (interna) ─────────────────────────────────────────

@dataclass
class RepairDistribution:
    dist_type:   str
    params:      dict
    aicc:        float
    mean:        float   # MTTR analítico da distribuição
    selected_by: str     # 'AICc' | 'fallback'


# ── Resultado por bloco reparável ─────────────────────────────────────────────

class RGAMetrics(BaseModel):
    lambda_:                 float
    beta:                    float
    trend:                   str
    mttf_at_t:               float
    intensity_at_t:          float
    expected_failures:       float
    mttr:                    float
    mttr_dist:               str     # distribuição ajustada aos repair times
    availability:            float
    birnbaum_importance:     float
    criticality_importance:  float


class BlockRGAResult(BaseModel):
    name:         str
    repairable:   bool = True
    model:        str
    repair_dist:  str   # distribuição ajustada aos repair times
    metrics:      RGAMetrics


# ── Métricas do sistema ───────────────────────────────────────────────────────

class SystemMetrics(BaseModel):
    metric_type: Literal["reliability", "availability"]
    value:       float   # R(t) ou A conforme metric_type
    mttf:        float | None = None
    bx_life:     float | None = None
    bx:          float | None = None
    availability: float | None = None


# ── Resposta completa ─────────────────────────────────────────────────────────

class CalcResponse(BaseModel):
    system:             str
    t:                  float
    R:                  float | None = None   # None se sistema for reparável
    F:                  float | None = None
    availability:       float | None = None   # None se sistema for não reparável
    blocks_nr:          list[BlockCalcResult] = []   # não reparáveis
    blocks_r:           list[BlockRGAResult]  = []   # reparáveis
    metrics:            SystemMetrics
    curve:              list[tuple[float, float]] | None = None


# ─────────────────────────────────────────────────────────────────────────────
# CRITÉRIOS PARA PROMETHEE II
# ─────────────────────────────────────────────────────────────────────────────

class ComponentCriteria(BaseModel):
    """
    Payload enxuto por componente — pronto para entrar no PROMETHEE II
    como alternativa com seus critérios de avaliação.
    """
    component:   str
    system:      str
    t:           float
    # Confiabilidade
    R_t:         float          # R(t) — quanto maior melhor
    F_t:         float          # F(t) = 1 - R(t) — quanto menor melhor
    # Vida
    mttf:        float          # MTTF — quanto maior melhor
    bx_life:     float          # Bx life — quanto maior melhor
    bx:          float          # percentil usado (ex: 10 para B10)
    # Taxa de falha
    hazard_t:    float          # λ(t) — quanto menor melhor
    # Importância
    birnbaum_importance:    float   # IB(t) — sensibilidade do sistema
    criticality_importance: float   # CI(t) — criticidade ponderada pela falha
    # Disponibilidade (apenas para componentes reparáveis)
    availability:           float | None = None
    mttr:                   float | None = None


class CriteriaResponse(BaseModel):
    system:     str
    t:          float
    bx:         float
    R_sistema:  float | None = None
    A_sistema:  float | None = None
    components: list[ComponentCriteria]

class BlockAllocationResult(BaseModel):
    name:        str
    R_current:   float   # R(t) atual
    R_target:    float   # R(t) necessário para atingir a meta
    delta_R:     float   # R_target - R_current (ganho necessário)
    feasibility: float   # dificuldade de melhoria (0-1)
    cost:        float   # C_i(R_target) — custo normalizado
    ib:          float   # Importância de Birnbaum em t


class OptimizeResponse(BaseModel):
    system:       str
    t:            float
    R_current:    float
    R_target:     float
    R_achieved:   float   # R_sys resultante da solução ótima
    total_cost:   float
    blocks:       list[BlockAllocationResult]
    feasible:     bool    # True se a meta é atingível


# ─────────────────────────────────────────────────────────────────────────────
# CURVA DE IMPORTÂNCIA DINÂMICA
# ─────────────────────────────────────────────────────────────────────────────

class ImportancePoint(BaseModel):
    t:   float
    ib:  float   # Importância de Birnbaum
    ci:  float   # Importância de Criticidade


class BlockImportanceCurve(BaseModel):
    name:   str
    dist:   str
    points: list[ImportancePoint]


class ImportanceCurveResponse(BaseModel):
    system:  str
    n_points: int
    blocks:  list[BlockImportanceCurve]
