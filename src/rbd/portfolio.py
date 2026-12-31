"""Mutually exclusive engineering alternatives for each physical block."""
import math
from typing import Literal

from pydantic import Field, model_validator
from rbd.bco import Inputs, Objective, block_inputs, search_options, reference
from rbd.models import Distribution


class Alternative(Inputs):
    name: str = Field(min_length=1, max_length=100)
    ci: float = Field(ge=0, le=1e10)
    model: Literal["weibull", "normal", "lognormal", "exponential"]
    params: dict[str, float]

    @model_validator(mode="after")
    def check(self):
        self.name = self.name.strip()
        if not self.name or self.name.casefold() == "manter":
            raise ValueError("Dê um nome distinto de Manter à proposta.")
        if round(self.ci, 2) != self.ci:
            raise ValueError("Ci deve ter até duas casas decimais.")
        keys = {"weibull":{"beta","eta"}, "normal":{"mu","sigma"},
                "lognormal":{"mu_ln","sigma_ln"}, "exponential":{"lambda_"}}
        if set(self.params) != keys[self.model] or any(
                not math.isfinite(v) or (k != "mu_ln" and v <= 0)
                for k,v in self.params.items()):
            raise ValueError("Parâmetros inválidos para a distribuição.")
        return self


class Catalog(Inputs):
    revision: int = Field(default=0, ge=0)
    ci_scale: float | None = Field(default=None, gt=0, le=1e10)
    alternatives: list[Alternative] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def distinct(self):
        if len({a.name.casefold() for a in self.alternatives}) != len(self.alternatives):
            raise ValueError("Nomes de alternativas repetidos no bloco.")
        return self


class Portfolio(Objective):
    mode: Literal["portfolio"]
    hours: float = Field(gt=0, le=1e12)
    target: float = Field(gt=0, le=1)
    seed: int = Field(default=42, ge=0, le=2**32-1)
    revisions: dict[str, int] = Field(min_length=1, max_length=100)


def optimize_portfolio(raw, request, blocks):
    if {b["name"]: b.get("catalog", {}).get("revision", 0) for b in blocks} != request.revisions:
        raise ValueError("Cadastro alterado. Reabra o BCO para atualizar as propostas.")
    rows = block_inputs(blocks)
    options = []
    for row in rows:
        if row.get("error"):
            raise ValueError(f"{row['name']}: {row['error']}")
        catalog = Catalog.model_validate(row["catalog"])
        try:
            base = reference(row, request.hours)
            choices = [("Manter", 0, base)]
            row["reference"] = base
            row["predictions"] = {}
            for a in catalog.alternatives:
                r = float(Distribution(a.model, a.params, 0).R(request.hours))
                if not 0 <= r <= 1:
                    raise ValueError("Probabilidade inválida.")
                row["predictions"][a.name] = r
                # A measured proposal is independent of the continuous cost curve.
                if request.objective != "reliability" or r > base:
                    choices.append((a.name, round(a.ci * 100), r))
        except (ArithmeticError, ValueError) as exc:
            raise ValueError(f"{row['name']}: revise parâmetros e missão.") from exc
        options.append(choices)
    if request.objective == "reliability":
        result = search_options(raw, request, [b["name"] for b in rows], options)
    else:
        from rbd.bco_ram import optimize_ram
        result = optimize_ram(raw, request, rows, options)
        for row in rows:
            row.pop("predictions", None)
            row.pop("reference", None)
    return dict(result, inputs=rows, mode="portfolio", objective=request.objective)
