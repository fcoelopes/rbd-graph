"""Discrete bee colony search for one planned shutdown, with an exact cross-check."""
from dataclasses import dataclass
from typing import Annotated, Literal
from scipy.special import log_ndtr
from itertools import islice, product
import math

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Component(Inputs):
    name: str = Field(min_length=1)
    age: float = Field(ge=0, le=1e12)
    beta: float = Field(gt=0, le=100)
    eta: float = Field(gt=0, le=1e12)
    overhaul: float | None = Field(default=None, ge=0, le=1e10)
    replacement: float | None = Field(default=None, ge=0, le=1e10)
    q: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def check_repair(self):
        for cost in (self.overhaul, self.replacement):
            if cost is not None and round(cost, 2) != cost:
                raise ValueError("Informe os custos com no máximo duas casas decimais.")
        if self.overhaul is not None and self.q is None:
            raise ValueError("Informe a fração de idade restante após revisão.")
        return self


class Allocation(Inputs):
    hours: float = Field(gt=0, le=1e12)
    target: float = Field(gt=0, le=1)
    seed: int = Field(default=42, ge=0, le=2**32-1)
    components: list[Component] = Field(min_length=1, max_length=100)


class Objective(Inputs):
    objective: Literal["reliability", "availability", "availability_mean", "continuity"] = "reliability"


class BlockAllocation(Objective):
    hours: float = Field(gt=0, le=1e12)
    target: float = Field(gt=0, le=1)
    seed: int = Field(default=42, ge=0, le=2**32-1)
    ages: dict[str, Annotated[float, Field(ge=0, le=1e12)]] = Field(min_length=1, max_length=100)


def block_inputs(blocks):
    from rbd.engine import fit_best

    rows = []
    for block in blocks:
        cp = block.get("custo_pmm")
        row = dict(name=block["name"], catalog=block.get("catalog", {}),
                   feasibility=block.get("feasibility"),
                   r_max=block.get("r_max"), cp=cp, cf=block.get("corrective_cost"),
                   q=block.get("repair_effectiveness_q", 0.0))
        rows.append(row)
        if block.get("model_type") == "repairable_crow":
            from rbd.engine import fit_crow_amsaa
            try:
                model = fit_crow_amsaa(block["ttf"], block.get("observation_end"))
                row.update(model="crow", params=dict(beta=model.beta, lambda_=model.lambda_),
                           age=block.get("observation_end") or sum(block["ttf"]))
            except (ValueError, RuntimeError, ArithmeticError):
                row["error"] = "Confira os tempos entre falhas do Crow-AMSAA."
        elif block.get("model_type") not in ("non_repairable", "replaceable") or block.get("failure_modes"):
            row["error"] = "Modelo incompatível com uma única distribuição de vida."
        elif not block.get("ttf"):
            row["error"] = "Cadastre os TTFs no bloco."
        else:
            try:
                override = block.get("selected_distribution")
                options = {"selected_distribution": override} if override is not None else {}
                dist, table, warn = fit_best(block["ttf"], block.get("suspended"), **options)
                if not all(map(math.isfinite, dist.params.values())):
                    raise ValueError
                row.update(model=dist.dist_type, params=dist.params, ad_warn=warn)
                if table:
                    row.update(next(entry for entry in table if entry.selected).model_dump(include={"ad", "ad_p", "ad_reason", "ad_replicates"}))
            except (RuntimeError, ValueError, ArithmeticError):
                row["error"] = "Não foi possível ajustar os TTFs e suspensões."
    return rows


@dataclass
class Fitted:
    name: str
    age: float
    overhaul: float | None
    q: float
    model: str
    params: dict
    replacement: None = None


def allocate_blocks(raw, request: BlockAllocation, blocks):
    inputs = block_inputs([b for b in blocks if b["name"] in request.ages])
    if {b["name"] for b in inputs} != set(request.ages):
        raise ValueError("Reabra a análise para atualizar os blocos.")
    rows = []
    for b in inputs:
        if "error" in b:
            raise ValueError(f"{b['name']}: {b['error']}")
        if b["cp"] is not None and not 0 <= b["cp"] <= 1e10:
            raise ValueError(f"{b['name']}: confira o custo preventivo.")
        rows.append(Fitted(b["name"], request.ages[b["name"]], b["cp"], b["q"],
                           b["model"], b["params"]))
    return dict(_search(raw, request, rows, inputs), inputs=inputs, objective=request.objective)


def survival(item, hours, q):
    age = item.age * q
    if isinstance(item, Fitted):
        p = item.params
        if item.model == "crow":
            return math.exp(-p["lambda_"]*((age+hours)**p["beta"] - age**p["beta"]))
        if item.model == "exponential":
            return math.exp(-hours * p["lambda_"])
        if item.model in ("normal", "lognormal"):
            def log_sf(t):
                if item.model == "normal":
                    return log_ndtr((p["mu"] - t) / p["sigma"])
                return log_ndtr((p["mu_ln"] - math.log(t)) / p["sigma_ln"]) if t else 0
            change = log_sf(age + hours) - log_sf(age)
            if not math.isfinite(change):
                raise ValueError(f"{item.name}: sobrevivência fora da faixa numérica.")
            return math.exp(change)
        beta, eta = p["beta"], p["eta"]
    else:
        beta, eta = item.beta, item.eta
    # Difference of cumulative hazards, stable also for short missions.
    try:
        increment = ((age+hours)/eta)**beta
        if age:
            increment *= -math.expm1(-beta * math.log1p(hours/age))
        if not math.isfinite(increment):
            raise ValueError("Revise a escala e a forma Weibull.")
        return math.exp(-increment)
    except OverflowError as exc:
        raise ValueError("Parâmetros Weibull fora da faixa numérica.") from exc


def evaluator(raw, names):
    """Compile each physical block once. Repeated leaves violate independence."""
    seen, visited = set(), set()

    def compile_gate(key):
        gate = raw["gates"].get(key)
        if not gate or not gate.get("children") or key in visited or len(visited) >= 256:
            raise ValueError("Confira gates vazios, repetidos ou profundidade excessiva.")
        visited.add(key)
        children = []
        for child in gate["children"]:
            tag = child["name"]
            if child["kind"] == "gate":
                children.append(compile_gate(tag))
            elif child["kind"] == "block" and tag in names and tag not in seen:
                seen.add(tag)
                children.append(lambda r, i=names.index(tag): r[:, i])
            else:
                raise ValueError(f"Bloco repetido ou sem parâmetros de cenário: {tag}")
        kind, k = gate["type"], gate.get("k", 1)
        if kind == "series":
            return lambda r: math.prod(f(r) for f in children)
        if kind == "parallel":
            return lambda r: 1 - math.prod(1-f(r) for f in children)
        if kind != "koon" or not 1 <= k <= len(children):
            raise ValueError("Confira o tipo e o k da votação.")

        def vote(r):
            # P(at least j successes), updated backwards for unequal probabilities.
            dp = np.zeros((k+1, len(r)))
            dp[0] = 1
            for i, f in enumerate(children, 1):
                p = f(r)
                m = min(k, i)
                dp[1:m+1] = dp[1:m+1]*(1-p) + dp[:m]*p
            return dp[k]
        return vote

    run = compile_gate(raw["root_gate"]["name"])
    if len(seen) != len(names):
        raise ValueError("Use uma linha por ativo conectado, sem duplicações ou órfãos.")
    return run


def allocate(raw, request: Allocation):
    return _search(raw, request, request.components)


def _search(raw, request, rows, inputs=None):
    options = []
    for b in rows:
        action = "Preventiva" if isinstance(b, Fitted) else "Revisar"
        choices = [("Manter", 0, 1), (action, b.overhaul, b.q), ("Trocar", b.replacement, 0)]
        options.append([(a, round(c*100), survival(b, request.hours, q))
                        for a, c, q in choices if c is not None])
    if inputs is not None and request.objective != "reliability":
        from rbd.bco_ram import optimize_ram
        return optimize_ram(raw, request, inputs, options)
    return search_options(raw, request, [b.name for b in rows], options)


def search_options(raw, request, names, options):
    evaluate = evaluator(raw, names)
    sizes = np.array(list(map(len, options)))
    total = math.prod(map(int, sizes))
    cost = np.zeros((len(names), int(sizes.max())), dtype=np.int64)
    prob = np.zeros_like(cost, dtype=float)
    for i, choices in enumerate(options):
        for j, (_, cents, r) in enumerate(choices):
            cost[i, j], prob[i, j] = cents, r
    ids = np.arange(len(names))
    initial = np.zeros(len(names), dtype=int)
    maximum = prob.argmax(axis=1)

    def score(plans):
        r = evaluate(prob[ids, plans])
        c = cost[ids, plans].sum(axis=1)
        order = np.lexsort((-r, c, np.maximum(0, request.target-r)))
        return plans[order], r[order], c[order]

    baseline = float(evaluate(prob[:, 0][None, :])[0])
    ceiling = float(evaluate(prob[ids, maximum][None, :])[0])
    result = dict(initial=baseline, maximum=ceiling, combinations=str(total), seed=request.seed)
    if ceiling < request.target:
        return dict(result, method="infeasible", plan=[])
    if baseline >= request.target:
        best, achieved, amount = initial, baseline, 0
        result["method"] = "baseline"
    else:
        rng = np.random.default_rng(request.seed)
        def scouts(n):
            return rng.integers(0, sizes, size=(n, len(names)))

        bees = scouts(48)
        bees[0], bees[1] = maximum, initial
        for _ in range(120):
            # Forward pass: test one intervention per bee.
            trial = bees.copy()
            col = rng.integers(len(names), size=len(bees))
            trial[np.arange(len(bees)), col] = rng.integers(0, sizes[col])
            ranked, values, cents = score(np.vstack((bees, trial)))
            # Backward pass: elite retention, recruitment and exploration.
            bees = np.vstack((ranked[:24], ranked[rng.integers(12, size=20)], scouts(4)))
        best, achieved, amount = ranked[0], values[0], cents[0]
        result.update(method="bco", bco_cost=int(amount)/100, bco_reliability=float(achieved))
        if total <= 100_000:
            # Bounded batches avoid materializing the full Cartesian product.
            plans = product(*(range(int(n)) for n in sizes))
            while batch := list(islice(plans, 1024)):
                ranked, values, cents = score(np.vstack((best, batch)))
                best, achieved, amount = ranked[0], values[0], cents[0]
            result["method"] = "exact"
    plan = []
    for i, j in enumerate(best):
        action, cents, after = options[i][j]
        plan.append(dict(name=names[i], action=action, cost=cents/100,
                         before=options[i][0][2], after=after))
    return dict(result, achieved=float(achieved), cost=int(amount)/100, plan=plan)


def reference(row, hours):
    from rbd.models import Distribution
    if row["model"] == "crow":
        return survival(Fitted(row["name"], row["age"], None, 1., "crow", row["params"]), hours, 1.)
    return float(Distribution(row["model"], row["params"], 0).R(hours))
