"""Discrete bee colony search for one planned shutdown, with an exact cross-check."""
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


def survival(item, hours, q):
    age = item.age * q
    # Difference of cumulative hazards, stable also for short missions.
    try:
        increment = ((age+hours)/item.eta)**item.beta
        if age:
            increment *= -math.expm1(-item.beta * math.log1p(hours/age))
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
    rows = request.components
    evaluate = evaluator(raw, [b.name for b in rows])
    options = []
    for b in rows:
        choices = [("Manter", 0, 1), ("Revisar", b.overhaul, b.q), ("Trocar", b.replacement, 0)]
        options.append([(a, round(c*100), survival(b, request.hours, q))
                        for a, c, q in choices if c is not None])
    sizes = np.array(list(map(len, options)))
    total = math.prod(map(int, sizes))
    cost = np.zeros((len(rows), 3), dtype=np.int64)
    prob = np.zeros_like(cost, dtype=float)
    for i, choices in enumerate(options):
        for j, (_, cents, r) in enumerate(choices):
            cost[i, j], prob[i, j] = cents, r
    ids = np.arange(len(rows))
    initial = np.zeros(len(rows), dtype=int)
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
            return rng.integers(0, sizes, size=(n, len(rows)))

        bees = scouts(48)
        bees[0], bees[1] = maximum, initial
        for _ in range(120):
            # Forward pass: test one intervention per bee.
            trial = bees.copy()
            col = rng.integers(len(rows), size=len(bees))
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
        plan.append(dict(name=rows[i].name, action=action, cost=cents/100,
                         before=options[i][0][2], after=after))
    return dict(result, achieved=float(achieved), cost=int(amount)/100, plan=plan)
