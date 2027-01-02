"""
models.py — Dataclasses internas e Pydantic models (request/response)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator, model_serializer
from scipy.stats import norm as _norm

CrowScenario = Literal["operational", "rga_continued", "rga_frozen"]
BlockModelType = Literal[
    "non_repairable",
    "replaceable",
    "failure_modes",
    "repairable_crow",
    "repairable_failure_modes",
]
FailureProcess = Literal["fitted_lifetime", "competing_modes", "crow_amsaa"]
RepairProcess = Literal["none", "replacement", "fitted_ttr", "fixed_mttr", "fallback_1h", "unknown"]
RepairPolicy = Literal[
    "perfect_repair",
    "minimal_repair",
    "imperfect_kijima_i",
    "imperfect_kijima_ii",
]


def infer_block_model_type(
    *,
    model_type: str | None = None,
    repairable: bool = False,
    repair_times: list[float] | None = None,
    failure_modes: list | None = None,
) -> BlockModelType:
    """Infere a semântica do bloco preservando compatibilidade com dados antigos."""
    allowed = {
        "non_repairable",
        "replaceable",
        "failure_modes",
        "repairable_crow",
        "repairable_failure_modes",
    }
    if model_type in allowed:
        return model_type  # type: ignore[return-value]
    if repairable:
        return "repairable_crow"
    if failure_modes:
        return "failure_modes"
    if repair_times:
        return "replaceable"
    return "non_repairable"


def infer_failure_process(
    *,
    model_type: str | None = None,
    failure_modes: list | None = None,
) -> FailureProcess:
    """Infere o processo que causa falha do bloco."""
    if model_type == "repairable_crow":
        return "crow_amsaa"
    if model_type in {"failure_modes", "repairable_failure_modes"} or failure_modes:
        return "competing_modes"
    return "fitted_lifetime"


def infer_repair_process(
    *,
    model_type: str | None = None,
    repairable: bool = False,
    repair_times: list[float] | None = None,
) -> RepairProcess:
    """Infere o processo que restaura o bloco após falha."""
    repair_times = repair_times or []
    if model_type in {"non_repairable", "failure_modes"} and not repairable:
        return "none"
    if model_type in {"replaceable", "repairable_crow", "repairable_failure_modes"} or repairable:
        if len(repair_times) >= 2:
            return "fitted_ttr"
        if len(repair_times) == 1:
            return "fixed_mttr"
        return "unknown" if model_type == "repairable_crow" or repairable else "fallback_1h"
    return "none"


def validate_block_semantics(
    *,
    model_type: str,
    failure_process: str,
    repair_process: str,
    repair_policy: str = "perfect_repair",
    repair_effectiveness_q: float = 0.0,
) -> None:
    """Valida combinações declarativas de modelo, falha, reparo e política."""
    expected_failure = infer_failure_process(model_type=model_type)
    if failure_process != expected_failure:
        raise ValueError(
            f"model_type={model_type} exige failure_process={expected_failure}."
        )

    if model_type == "non_repairable" and repair_process != "none":
        raise ValueError("model_type=non_repairable exige repair_process=none.")

    if model_type == "failure_modes" and repair_process != "none":
        raise ValueError("model_type=failure_modes ainda exige repair_process=none.")

    if model_type in {"replaceable", "repairable_crow", "repairable_failure_modes"} and repair_process == "none":
        raise ValueError(f"model_type={model_type} exige processo de reparo.")

    if repair_process == "none":
        if repair_policy != "perfect_repair" or repair_effectiveness_q != 0.0:
            raise ValueError("repair_process=none exige perfect_repair com q=0.")
        return

    if repair_policy == "perfect_repair" and repair_effectiveness_q != 0.0:
        raise ValueError("perfect_repair exige repair_effectiveness_q=0.")

    if repair_policy == "minimal_repair" and repair_effectiveness_q != 1.0:
        raise ValueError("minimal_repair exige repair_effectiveness_q=1.")

    if repair_policy in {"imperfect_kijima_i", "imperfect_kijima_ii"}:
        if not 0.0 < repair_effectiveness_q < 1.0:
            raise ValueError("Kijima exige repair_effectiveness_q em (0, 1).")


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

    def hazard(self, t: float) -> float:
        """Taxa instantânea de falha do mesmo ajuste usado em R(t)."""
        if t < 0:
            raise ValueError("O tempo deve ser não negativo.")
        p = self.params
        match self.dist_type:
            case "weibull":
                if t == 0:
                    return math.inf if p["beta"] < 1 else (1 / p["eta"] if p["beta"] == 1 else 0.0)
                return (p["beta"] / p["eta"]) * ((t / p["eta"]) ** (p["beta"] - 1))
            case "exponential":
                return p["lambda_"]
            case "normal":
                if t == 0:
                    return 0.0  # R(t) é definida como 1 para t <= 0.
                z = (t - p["mu"]) / p["sigma"]
                return math.exp(_norm.logpdf(z) - _norm.logsf(z)) / p["sigma"]
            case "lognormal":
                if t == 0:
                    return 0.0
                z = (math.log(t) - p["mu_ln"]) / p["sigma_ln"]
                return math.exp(_norm.logpdf(z) - _norm.logsf(z)) / (t * p["sigma_ln"])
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
        """Inverso da intensidade atual, não a média até a próxima falha"""
        rho = self.intensity(t)
        return 1.0 / rho if rho > 0 else float("inf")

    @property
    def trend(self) -> str:
        if self.beta < 1.0:
            return "melhoria"
        if self.beta > 1.0:
            return "deterioração"
        return "estável"

    def __str__(self) -> str:
        return f"Crow-AMSAA(λ={self.lambda_:.6g}, β={self.beta:.4f}) [{self.trend}]"


# ─────────────────────────────────────────────────────────────────────────────
# PYDANTIC — REQUEST MODELS
# ─────────────────────────────────────────────────────────────────────────────

class _SystemName(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def name_required(cls, v: str) -> str:
        name = v.strip()
        if not name:
            raise ValueError("Nome do sistema é obrigatório.")
        if "/" in name:
            raise ValueError("Nome do sistema não pode conter '/'.")
        return name


class SystemCreate(_SystemName):
    pass


class SystemUpdate(_SystemName):
    pass


class AuthRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


class UserResponse(BaseModel):
    username: str


class BlockCreate(BaseModel):
    name:         str
    model_type:   BlockModelType | None = None
    failure_process: FailureProcess | None = None
    repair_process:  RepairProcess | None = None
    crow_scenario: CrowScenario = "operational"
    observation_end: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    time_format: Literal["tbf", "tte"] = Field(default="tbf", exclude=True)
    ttf:          list[float] = []
    suspended:    list[float] = []    # right-censored: itens ainda em operação
    repairable:   bool        = False
    repair_times: list[float] = []
    repair_policy: RepairPolicy = "perfect_repair"
    repair_effectiveness_q: float | None = None
    feasibility:  float       = 0.5
    r_max:        float       = 1.0
    custo_pmm:    float | None = None
    corrective_cost: float | None = None
    codigo_bom:   str | None   = None

    @field_validator("corrective_cost")
    @classmethod
    def maintenance_cost_valid(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Custos de manutenção devem ser positivos e finitos.")
        return value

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

    @field_validator("repair_effectiveness_q")
    @classmethod
    def repair_effectiveness_q_range(cls, v: float | None) -> float | None:
        if v is not None and not 0.0 <= v <= 1.0:
            raise ValueError("repair_effectiveness_q deve estar em [0, 1].")
        return v

    @model_validator(mode="after")
    def normalize_model_type(self) -> "BlockCreate":
        _normalize_block_semantics(self, update=False)
        if self.corrective_cost is not None:
            if self.custo_pmm is None or not math.isfinite(self.custo_pmm) or self.custo_pmm <= 0:
                raise ValueError("Informe um custo PMM positivo para calcular a manutenção.")
            if self.corrective_cost <= self.custo_pmm:
                raise ValueError("O custo corretivo deve superar o custo PMM.")
        return self


class BlockUpdate(BaseModel):
    name:         str | None = None
    model_type:   BlockModelType | None = None
    failure_process: FailureProcess | None = None
    repair_process:  RepairProcess | None = None
    crow_scenario: CrowScenario = "operational"
    observation_end: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    time_format: Literal["tbf", "tte"] = Field(default="tbf", exclude=True)
    ttf:          list[float] = []
    suspended:    list[float] = []
    repairable:   bool        = False
    repair_times: list[float] = []
    repair_policy: RepairPolicy = "perfect_repair"
    repair_effectiveness_q: float | None = None
    feasibility:  float       = 0.5
    r_max:        float       = 1.0
    custo_pmm:    float | None = None
    corrective_cost: float | None = None
    codigo_bom:   str | None   = None

    @field_validator("name")
    @classmethod
    def name_valid(cls, v: str | None) -> str | None:
        if v is None:
            return v
        name = v.strip()
        if not name:
            raise ValueError("Nome do bloco é obrigatório.")
        if "/" in name:
            raise ValueError("Nome do bloco não pode conter '/'.")
        return name

    @field_validator("corrective_cost")
    @classmethod
    def maintenance_cost_valid(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Custos de manutenção devem ser positivos e finitos.")
        return value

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

    @field_validator("ttf", "suspended", "repair_times")
    @classmethod
    def positive_times(cls, v: list[float]) -> list[float]:
        if any(x <= 0 for x in v):
            raise ValueError("Todos os tempos devem ser > 0.")
        return v

    @field_validator("repair_effectiveness_q")
    @classmethod
    def repair_effectiveness_q_range(cls, v: float | None) -> float | None:
        if v is not None and not 0.0 <= v <= 1.0:
            raise ValueError("repair_effectiveness_q deve estar em [0, 1].")
        return v

    @model_validator(mode="after")
    def normalize_model_type(self) -> "BlockUpdate":
        _normalize_block_semantics(self, update=True)
        if self.corrective_cost is not None:
            if self.custo_pmm is None or not math.isfinite(self.custo_pmm) or self.custo_pmm <= 0:
                raise ValueError("Informe um custo PMM positivo para calcular a manutenção.")
            if self.corrective_cost <= self.custo_pmm:
                raise ValueError("O custo corretivo deve superar o custo PMM.")
        return self


def _normalize_block_semantics(block: BlockCreate | BlockUpdate, *, update: bool) -> None:
    if not all(math.isfinite(t) for t in block.ttf + block.repair_times):
        raise ValueError("Tempos devem ser finitos.")
    if block.model_type == "repairable_crow":
        block.repairable = True
    if block.repairable and block.model_type is None:
        block.model_type = "repairable_crow"
    if block.model_type is None:
        block.model_type = infer_block_model_type(
            repairable=block.repairable, repair_times=block.repair_times,
        )
    if update or block.failure_process is None:
        block.failure_process = infer_failure_process(model_type=block.model_type)
    if block.time_format == "tte":
        if block.model_type != "repairable_crow":
            raise ValueError("TTE é exclusivo do Crow-AMSAA.")
        gaps = [t - prev for prev, t in zip([0.] + block.ttf, block.ttf)]
        if any(gap <= 0 for gap in gaps):
            raise ValueError("Os tempos acumulados devem ser estritamente crescentes.")
        block.ttf = gaps
        block.time_format = "tbf"
    if block.crow_scenario != "operational" and block.model_type != "repairable_crow":
        raise ValueError("Cenário RGA exclusivo do Crow-AMSAA.")
    if block.observation_end is not None:
        if block.model_type != "repairable_crow":
            raise ValueError("Exposição final é exclusiva do Crow-AMSAA.")
        last = math.fsum(block.ttf)
        if block.observation_end < last and not math.isclose(block.observation_end, last, rel_tol=1e-12):
            raise ValueError("O encerramento por tempo deve alcançar a última falha.")
    if update or block.repair_process is None:
        block.repair_process = infer_repair_process(
            model_type=block.model_type,
            repairable=block.repairable,
            repair_times=block.repair_times,
        )
    if block.model_type == "repairable_crow":
        block.repair_process = infer_repair_process(model_type=block.model_type, repair_times=block.repair_times)
    elif block.repair_process == "unknown":
        raise ValueError("Reparo desconhecido é exclusivo do Crow-AMSAA.")
    if update and block.ttf and len(block.ttf) < 2:
        raise ValueError("Mínimo 2 TTFs para ajuste.")
    if block.repair_policy == "perfect_repair":
        if block.repair_effectiveness_q not in (None, 0.0):
            raise ValueError("perfect_repair exige repair_effectiveness_q = 0.")
        block.repair_effectiveness_q = 0.0
    elif block.repair_policy == "minimal_repair":
        if block.repair_effectiveness_q not in (None, 1.0):
            raise ValueError("minimal_repair exige repair_effectiveness_q = 1.")
        block.repair_effectiveness_q = 1.0
    elif block.repair_effectiveness_q is None or not 0.0 < block.repair_effectiveness_q < 1.0:
        raise ValueError("Kijima exige repair_effectiveness_q em (0, 1).")
    validate_block_semantics(
        model_type=block.model_type,
        failure_process=block.failure_process,
        repair_process=block.repair_process,
        repair_policy=block.repair_policy,
        repair_effectiveness_q=block.repair_effectiveness_q,
    )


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


class GateUpdate(BaseModel):
    name: str | None = None
    type: Literal["series", "parallel", "koon"]
    k:    int = 1

    @field_validator("name")
    @classmethod
    def name_valid(cls, v: str | None) -> str | None:
        if v is None:
            return v
        name = v.strip()
        if not name:
            raise ValueError("Nome do gate é obrigatório.")
        if "/" in name:
            raise ValueError("Nome do gate não pode conter '/'.")
        return name

    @field_validator("k")
    @classmethod
    def k_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("k deve ser >= 1.")
        return v


class BlockConnectRequest(BaseModel):
    gate: str
    position: int | None = Field(default=None, ge=0)


class GateConnectRequest(BaseModel):
    target:      str
    target_type: Literal["gate", "system"]
    position: int | None = Field(default=None, ge=0)


class GateInsertAfterRequest(BaseModel):
    gate: str


class GateParallelBranchRequest(BaseModel):
    parallel_gate: str
    series_gate: str

    @field_validator("parallel_gate", "series_gate")
    @classmethod
    def name_valid(cls, value: str) -> str:
        name = value.strip()
        if not name or "/" in name:
            raise ValueError("Nome do gate deve ser preenchido e não pode conter '/'.")
        return name


class GateParallelWithRequest(BaseModel):
    parallel_gate: str
    other_gate: str

    @field_validator("parallel_gate", "other_gate")
    @classmethod
    def name_valid(cls, value: str) -> str:
        name = value.strip()
        if not name or "/" in name:
            raise ValueError("Nome do gate deve ser preenchido e não pode conter '/'.")
        return name


class SystemConnectRequest(BaseModel):
    gate: str


class FailureModeCreate(BaseModel):
    name:      str
    ttf:       list[float]
    suspended: list[float] = []   # right-censored externos ao modo

    @field_validator("name")
    @classmethod
    def name_valid(cls, value: str) -> str:
        value = value.strip()
        if not value or "/" in value:
            raise ValueError("Nome do modo deve ser preenchido e não pode conter '/'.")
        return value

    @field_validator("ttf")
    @classmethod
    def ttf_valid(cls, values: list[float]) -> list[float]:
        if not values or any(not math.isfinite(value) or value <= 0 for value in values):
            raise ValueError("Informe ao menos um TTF maior que zero para o modo.")
        return values

    @field_validator("suspended")
    @classmethod
    def suspended_valid(cls, values: list[float]) -> list[float]:
        if any(not math.isfinite(value) or value <= 0 for value in values):
            raise ValueError("As suspensões devem ser maiores que zero.")
        return values


class FailureModeUpdate(FailureModeCreate):
    """Substitui nome e observações de um modo já cadastrado."""


def _validate_append_ttf(v: list[float]) -> list[float]:
    if not v:
        raise ValueError("Informe ao menos 1 TTF para acrescentar.")
    if any(x <= 0 for x in v):
        raise ValueError("Todos os TTFs devem ser > 0.")
    return v


class FailureModeAppend(BaseModel):
    ttf: list[float]

    @field_validator("ttf")
    @classmethod
    def ttf_valid(cls, v: list[float]) -> list[float]:
        return _validate_append_ttf(v)


class BlockTTFAppend(BaseModel):
    ttf: list[float]

    @field_validator("ttf")
    @classmethod
    def ttf_valid(cls, v: list[float]) -> list[float]:
        return _validate_append_ttf(v)


class BlockSuspendedAppend(BaseModel):
    suspended: list[float]

    @field_validator("suspended")
    @classmethod
    def suspended_valid(cls, values: list[float]) -> list[float]:
        if not values or any(not math.isfinite(value) or value <= 0 for value in values):
            raise ValueError("Informe ao menos uma suspensão maior que zero.")
        return values


class CanvasPayload(BaseModel):
    version: int = 1
    interpretation: Literal["canvas", "graph"] = "canvas"
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    viewport: dict[str, Any] | None = None

    @field_validator("version")
    @classmethod
    def version_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("version deve ser >= 1.")
        return v


# ─────────────────────────────────────────────────────────────────────────────
# PYDANTIC — RESPONSE MODELS
# ─────────────────────────────────────────────────────────────────────────────

class SystemResponse(BaseModel):
    id: str
    name: str


class BlockResponse(BaseModel):
    crow_scenario: CrowScenario = "operational"
    observation_end: float | None = None
    name:         str
    model_type:   BlockModelType
    failure_process: FailureProcess | None = None
    repair_process:  RepairProcess | None = None
    ttf:          list[float]
    suspended:    list[float]
    repairable:   bool
    repair_times: list[float]
    repair_policy: RepairPolicy = "perfect_repair"
    repair_effectiveness_q: float = 0.0
    feasibility:  float
    r_max:        float
    custo_pmm:    float | None = None
    corrective_cost: float | None = None
    codigo_bom:   str | None = None
    system:       str

    @model_serializer(mode="wrap")
    def serialize_block(self, handler):
        data = handler(self)
        if self.model_type != "repairable_crow":
            data.pop("observation_end", None)
            data.pop("crow_scenario", None)
        return data

    @model_validator(mode="after")
    def fill_processes(self) -> "BlockResponse":
        if self.failure_process is None:
            self.failure_process = infer_failure_process(model_type=self.model_type)
        if self.repair_process is None:
            self.repair_process = infer_repair_process(
                model_type=self.model_type,
                repairable=self.repairable,
                repair_times=self.repair_times,
            )
        return self


class BlockFeasibilityUpdate(BaseModel):
    feasibility: float
    criteria_breakdown: dict | None = None   # decomposição por critério (opcional)

    @field_validator("feasibility")
    @classmethod
    def feasibility_range(cls, v: float) -> float:
        if not (0.0 <= v < 1.0):
            raise ValueError("feasibility deve estar em [0, 1).")
        return v

class BlockCostUpdate(BaseModel):
    custo_pmm:  float
    codigo_bom: str | None = None


class GateResponse(BaseModel):
    name:   str
    type:   str
    k:      int
    system: str


class FailureModeResponse(BaseModel):
    name:      str
    ttf:       list[float]
    suspended: list[float] = []
    block:     str
    system:    str


class FailureModeCalcResult(BaseModel):
    name:       str
    dist:       str
    fit_method: str = "MLE"
    R_t:        float
    aicc_table: list[AICcEntry]
    ad_warn:    bool


class AICcEntry(BaseModel):
    dist_type: str
    params: dict[str, float] = Field(default_factory=dict)
    fit_method: str = "MLE"
    aicc:      float
    ad:        float         # estatística Anderson-Darling
    ad_warn:   bool
    ad_p: float | None = None
    ad_reason: str | None = None
    ad_replicates: int = 0
    selected:  bool


# ── Resultado por bloco não reparável ────────────────────────────────────────

class ImportancePair(BaseModel):
    birnbaum: float
    criticality: float


class AnalyticalImportance(BaseModel):
    # Legacy scalar fields follow the primary system metric.
    reliability_importance: ImportancePair | None = None
    availability_importance: ImportancePair | None = None


class BlockMetrics(AnalyticalImportance):
    mttf:                    float
    bx_life:                 float
    bx:                      float
    hazard_t:                float
    birnbaum_importance:     float
    criticality_importance:  float
    R_equipamento:           float = 0.0
    R_sistema:               float = 0.0
    custo_pmm:               float | None = None
    custo_falha_esperado:    float | None = None   # F(t) × custo_pmm


class BlockCalcResult(BaseModel):
    confidence: dict[str, Any] | None = None
    name:          str
    model_type:    BlockModelType = "non_repairable"
    failure_process: FailureProcess | None = None
    repair_process:  RepairProcess | None = None
    repairable:    bool = False
    dist:          str
    fit_method:    str = "MLE"
    R_t:           float
    aicc_table:    list[AICcEntry]
    ad_warn:       bool
    metrics:       BlockMetrics
    life_curve:    list[tuple[float, float, float | None]] = []  # (h, R(t), hazard/h)
    failure_modes: list["FailureModeCalcResult"] = []

    @model_validator(mode="after")
    def fill_processes(self) -> "BlockCalcResult":
        if self.failure_process is None:
            self.failure_process = infer_failure_process(
                model_type=self.model_type,
                failure_modes=self.failure_modes,
            )
        if self.repair_process is None:
            self.repair_process = infer_repair_process(
                model_type=self.model_type,
                repairable=self.repairable,
            )
        return self


# ── Distribuição de reparo (interna) ─────────────────────────────────────────

@dataclass
class RepairDistribution:
    dist_type:   str
    params:      dict
    aicc:        float
    mean:        float   # MTTR analítico da distribuição
    selected_by: str     # 'AICc' | 'fallback'


# ── Resultado por bloco reparável ─────────────────────────────────────────────

class RGAMetrics(AnalyticalImportance):
    lambda_:                 float
    beta:                    float
    trend:                   str
    mttf_at_t:               float
    intensity_at_t:          float
    expected_failures:       float
    mttr:                    float | None
    mttr_dist:               str     # distribuição ajustada aos repair times
    availability:            float | None
    birnbaum_importance:     float
    criticality_importance:  float


class BlockRGAResult(BaseModel):
    confidence: dict[str, Any] | None = None
    R_t: float | None = None
    name:         str
    model_type:   BlockModelType = "repairable_crow"
    failure_process: FailureProcess = "crow_amsaa"
    repair_process:  RepairProcess | None = None
    repairable:   bool = True
    model:        str
    repair_dist:  str   # distribuição ajustada aos repair times
    metrics:      RGAMetrics
    life_curve:   list[tuple[float, float, float | None]] = []  # P[N(0,t)=0], intensidade/h

    @model_validator(mode="after")
    def fill_processes(self) -> "BlockRGAResult":
        if self.repair_process is None:
            self.repair_process = infer_repair_process(
                model_type=self.model_type,
                repairable=self.repairable,
            )
        return self


# ── Métricas do sistema ───────────────────────────────────────────────────────

class SystemMetrics(BaseModel):
    availability_method: Literal["current_intensity_proxy"] | None = None
    metric_type: Literal["reliability", "availability"]
    value:       float   # R(t) ou A conforme metric_type
    mttf:        float | None = None
    bx_life:     float | None = None
    bx:          float | None = None
    availability: float | None = None


# ── Resposta completa ─────────────────────────────────────────────────────────

class ConfidenceRequest(BaseModel):
    model_config = {"extra":"forbid", "allow_inf_nan":False}
    t: float = Field(gt=0)
    bx: float = Field(default=10., gt=0, lt=100)
    method: Literal["fisher", "lr"] = "fisher"
    level: float = Field(default=.95, gt=.5, lt=1.)
    side: Literal["both","lower","upper"] = "both"
    exposures: dict[str, float] = Field(default_factory=dict)

    @field_validator("exposures")
    @classmethod
    def valid_times(cls, times):
        if any(not math.isfinite(t) or t <= 0 for t in times.values()):
            raise ValueError("Informe exposições positivas e finitas.")
        return times


class CalcResponse(BaseModel):
    confidence: dict[str, Any] | None = None
    _prior_updates: list[dict] = PrivateAttr(default_factory=list)

    system:             str
    t:                  float
    R:                  float | None = None   # missão sem restauração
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
    importance_basis: Literal["reliability", "availability"] = "reliability"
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
    cost:        float   # C_i(R_target) — índice de custo normalizado, não monetário
    ib:          float   # Importância de Birnbaum em t


class OptimizeResponse(BaseModel):
    system:       str
    t:            float
    R_current:    float
    R_target:     float
    R_achieved:   float   # R_sys resultante da solução ótima
    total_cost:   float   # soma dos índices normalizados; não representa moeda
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


# ─────────────────────────────────────────────────────────────────────────────
# SUMMARY — visão hierárquica por equipamento
# ─────────────────────────────────────────────────────────────────────────────

class FailureModeSummary(BaseModel):
    name: str
    R_t:  float
    dist: str


class BlockSummary(BaseModel):
    name:          str
    model_type:    BlockModelType
    failure_process: FailureProcess | None = None
    repair_process:  RepairProcess | None = None
    R_t:           float
    dist:          str
    failure_modes: list[FailureModeSummary] = []

    @model_validator(mode="after")
    def fill_processes(self) -> "BlockSummary":
        if self.failure_process is None:
            self.failure_process = infer_failure_process(
                model_type=self.model_type,
                failure_modes=self.failure_modes,
            )
        if self.repair_process is None:
            self.repair_process = infer_repair_process(model_type=self.model_type)
        return self


class GateSummary(BaseModel):
    name:      str
    gate_type: str
    R_t:       float
    blocks:    list[BlockSummary]     = []
    children:  list["GateSummary"]   = []


class SummaryResponse(BaseModel):
    system:   str
    t:        float
    R_sistema: float
    root:     GateSummary


# ─────────────────────────────────────────────────────────────────────────────
# BOCPD
# ─────────────────────────────────────────────────────────────────────────────

class RegimeResult(BaseModel):
    start:  int
    end:    int
    n:      int
    mean:   float
    std:    float
    trend:  str   # "subindo" | "caindo" | "estável"


class BOCPDResponse(BaseModel):
    system:            str
    block:             str
    metric:            str
    n_points:          int
    hazard_lambda:     float
    n_changepoints:    int
    detected:          list[int]
    changepoint_probs: list[float]
    map_run_lengths:   list[int]
    regimes:           list[RegimeResult]


# ─────────────────────────────────────────────────────────────────────────────
# ARINC ALLOCATION
# ─────────────────────────────────────────────────────────────────────────────

class ARINCAllocationResult(BaseModel):
    name:          str
    lambda_hist:   float   # λ histórica = 1/MTTF (não reparável) ou intensidade (reparável)
    weight:        float   # W_i / ΣW_i — participação proporcional na falha do sistema
    lambda_target: float   # λ alocada = weight × λ_system_req
    mtbf_target:   float   # 1 / lambda_target — meta MTBF para este bloco
    mtbf_current:  float   # MTBF atual (baseline)
    gap:           float   # mtbf_target − mtbf_current
                           # > 0 → precisa melhorar (revisar plano PM)
                           # < 0 → acima da meta (pode relaxar frequência)


class ARINCResponse(BaseModel):
    system:              str
    t:                   float
    mtbf_system_req:     float   # MTBF alvo do sistema (input)
    lambda_system_req:   float   # 1 / mtbf_system_req
    lambda_system_hist:  float   # taxa equivalente do sistema (série: soma das λ)
    mtbf_system_hist:    float   # MTBF do RBD; em série, equivalente a 1/Σλ
    R_system_allocated:  float   # R(t) resultante das metas na topologia real
    blocks:              list[ARINCAllocationResult]


# ─────────────────────────────────────────────────────────────────────────────
# ARINC-IC ALLOCATION
# ─────────────────────────────────────────────────────────────────────────────
#
# Extensão do ARINC clássico que incorpora Criticality Importance (IC) e
# Feasibility como critérios de alocação:
#
#   W_i = IC_i × (1 - f_i)   se f_i ≤ f_max
#   W_i = 0                   se f_i > f_max  (excluído — melhoria inviável)
#
# IC captura simultaneamente sensibilidade estrutural (Birnbaum) e frequência
# de falha — não há necessidade de usar ambos separadamente.
#
# Dois outputs por bloco:
#   λ_target → meta operacional: converte em MTBF e define periodicidade PM
#   R_target → meta de projeto: indica se a melhoria requer redesign (CAPEX)
#              ou pode ser atingida via manutenção (OPEX)
# ─────────────────────────────────────────────────────────────────────────────

class ARINCICBlockResult(BaseModel):
    name:        str

    # Critérios usados na ponderação
    ic:          float   # Criticality Importance CI(t) = IB × F_i / F_sys
    feasibility: float   # Dificuldade de melhoria (0=fácil, 1=impossível)
    weight:      float   # W_i = IC_i × (1 - f_i) normalizado; 0 se excluído
    excluded:    bool    # True se f_i > f_max — fora do escopo de otimização

    # Estado atual
    lambda_current: float   # λ atual = 1/MTTF
    mtbf_current:   float   # MTTF atual (h)
    R_current:      float   # R(t) atual

    # Output 1 — meta operacional (manutenção / SAP PM)
    lambda_target:     float | None   # None para bloco fora da alocação
    mtbf_target:       float | None
    mtbf_gap:          float | None
    pm_interpretation: str     # interpretação direta para o planejador PM

    # Output 2 — meta de projeto (CAPEX vs OPEX)
    R_target:               float | None   # None para bloco fora da alocação
    delta_R:                float | None
    capex_signal:           bool    # True se delta_R sugere redesign
    project_interpretation: str     # "manutenção suficiente" ou "avaliar redesign"


class ARINCICResponse(BaseModel):
    system:               str
    t:                    float
    feasibility_threshold: float   # f_max usado como limiar de exclusão

    # Requisito do sistema
    mtbf_system_req:   float
    lambda_system_req: float

    # Contexto do sistema em t
    R_system: float
    F_system: float
    R_system_allocated: float  # meta reavaliada na topologia, com excluídos no estado atual

    # Blocos separados por elegibilidade
    blocks_active:   list[ARINCICBlockResult]   # participam da alocação
    blocks_excluded: list[ARINCICBlockResult]   # feasibility > f_max

    # Nota metodológica
    method_note: str


# ─────────────────────────────────────────────────────────────────────────────
# SIMULAÇÃO RAM — MCS
# ─────────────────────────────────────────────────────────────────────────────

class SimBlockResult(BaseModel):
    initial_operating_age: float = 0.
    availability_curve: list[float] = Field(default_factory=list)
    system_stops: float = 0.
    name:                  str
    failure_process:       FailureProcess | None = None
    repair_process:        RepairProcess | None = None
    repair_source:         RepairProcess | str | None = None
    repair_policy:         RepairPolicy = "perfect_repair"
    repair_effectiveness_q: float = 0.0
    availability_mean:     float          # Disponibilidade média simulada do bloco
    mttf_sim:              float | None   # MTTF estimado via T_missao/ENF
    mttf_analytic:         float          # MTTF analítico (validação cruzada)
    mttf_delta_pct:        float | None   # None quando não houve falha simulada
    enf:                   float          # Número esperado de falhas em T_missao
    downtime_contrib_pct:  float          # % de iterações com pelo menos 1 falha


class SimulationResponse(BaseModel):
    A_mean_ci: list[float] | None = None
    availability_final: float
    mission_success: float
    uninterrupted_runs: int
    system:     str
    T_missao:   float
    n_sim:      int
    n_workers:  int
    elapsed_s:  float
    confidence: float

    # Disponibilidade média
    A_mean:  float
    A_p_lo:  float   # percentil inferior do IC
    A_p_hi:  float   # percentil superior do IC

    # ENF e MTTR
    ENF_system:     float   # falhas de sistema esperadas
    enf_individual: float   # soma das falhas individuais
    MTTR_sim:       float   # MTTR médio observado na simulação

    # Curvas temporais (n_points pontos em [0, T_missao])
    t_points:      list[float]
    R_mean:        list[float]
    R_p_lo:        list[float]
    R_p_hi:        list[float]
    A_mean_curve:  list[float]
    A_p_lo_curve:  list[float]
    A_p_hi_curve:  list[float]

    # Maintainability CDF (amostra dos TTRs observados)
    M_cdf_times:  list[float]
    M_cdf_values: list[float]

    # Por bloco
    blocks: list[SimBlockResult]

    method_note: str
