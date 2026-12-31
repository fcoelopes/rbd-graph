"""Budgeted bee search over complete RAM trajectories, not static gate marginals."""
from dataclasses import replace
from itertools import product
from math import prod

import numpy as np

from rbd.bco import evaluator
from rbd.engine_sim import _build_block_specs, _run_chunk, _wilson

SCREEN = 800
VALIDATE = 8000
LIMIT = 48


def _sample(raw, specs, names, request, n, seed):
    t = request.hours
    chunk = _run_chunk((n, specs, raw, names, t, [t], seed))
    if request.objective == "availability_mean":
        samples = chunk["uptime"] / t
        components = chunk["block_uptime"].mean(axis=0) / t
    elif request.objective == "availability":
        samples = chunk["avail"][:, -1]
        components = chunk["block_up_counts"][:, -1] / n
    else:
        samples = ~chunk["sys_fail"][:, -1]
        components = (chunk["enf"] == 0).mean(axis=0)
    value = float(samples.mean())
    if request.objective == "availability_mean":
        half = 1.96 * samples.std(ddof=1) / np.sqrt(n)
        bounds = (max(0., value-half), min(1., value+half))
    else:
        bounds = _wilson(value, n, .95)
    return value, list(map(float, bounds)), components.tolist()


def _candidates(sizes, score, rng):
    baseline = (0,) * len(sizes)
    if prod(sizes) <= LIMIT:
        return list(product(*(range(s) for s in sizes)))
    # Scout, recruit from successful bees, change one intervention, retain elites.
    def scout():
        return tuple(int(i) for i in rng.integers(sizes))

    active = [i for i,s in enumerate(sizes) if s > 1]
    bees = {baseline, tuple(s-1 for s in sizes)}
    for _ in range(8):
        bees.add(scout())
    for _ in range(6):
        elite = sorted(bees, key=score)[:4]
        for _ in range(12):
            if len(bees) >= LIMIT:
                break
            trial = list(elite[rng.integers(len(elite))])
            j = rng.choice(active)
            trial[j] = int(rng.integers(sizes[j]))
            bees.add(tuple(trial) if rng.random() < .75 else scout())
    return sorted(bees)


def optimize_ram(raw, request, rows, options):
    names = [b["name"] for b in rows]
    evaluator(raw, names)  # same topology checks as the reliability search
    specs = {s.name:s for s in _build_block_specs(raw)}
    variants = []
    for row, choices in zip(rows, options):
        name = row["name"]
        original = specs[name]
        age = request.ages[name] if hasattr(request, "ages") else original.initial_age
        keep = replace(original, initial_age=age)
        group = [keep]
        if hasattr(request, "ages"):
            if len(choices) > 1:
                group.append(replace(keep, initial_age=age*row["q"]))
        else:
            for alt in row["catalog"].get("alternatives", []):
                group.append(replace(keep, initial_age=0., failure_process="fitted_lifetime",
                                     dist_type=alt["model"], dist_params=alt["params"], mode_dists=None))
        variants.append(group)

    sizes = list(map(len, options))
    baseline = (0,) * len(names)
    cache = {}

    def cost(plan):
        return sum(o[j][1] for o,j in zip(options,plan))

    def run(plan, n, seed):
        selected = [group[j] for group,j in zip(variants,plan)]
        return _sample(raw, selected, names, request, n, seed)

    def score(plan):
        if plan not in cache:
            cache[plan] = run(plan, SCREEN, request.seed)[0]
        value = cache[plan]
        return max(0., request.target-value), cost(plan), -value, plan

    plans = _candidates(sizes, score, np.random.default_rng(request.seed))
    ranked = sorted(plans, key=score)
    # Re-evaluate the baseline and shortlisted plans on a fresh stream.
    seed = request.seed + 1
    start = run(baseline, VALIDATE, seed)
    checked = {baseline:start}
    for plan in ranked:
        if start[1][0] >= request.target or len(checked) >= 6:
            break
        if plan not in checked:
            checked[plan] = run(plan, VALIDATE, seed)
    feasible = [p for p,(_,ci,_) in checked.items() if ci[0] >= request.target]
    best = (min(feasible, key=lambda p:(cost(p),-checked[p][0],p)) if feasible
            else max(checked, key=lambda p:(checked[p][0],-cost(p))))
    value, interval, components = checked[best]
    result = dict(objective=request.objective, initial=start[0], initial_interval=start[1],
                  interval=interval, estimate=value, seed=request.seed, validation_seed=seed,
                  simulations=VALIDATE, evaluated=len(cache), validated=len(checked),
                  combinations=str(prod(sizes)), plan=[], method="unconfirmed")
    if not feasible:
        return result
    for i,j in enumerate(best):
        action,cents,_ = options[i][j]
        result["plan"].append(dict(name=names[i],action=action,cost=cents/100,
                                   before=start[2][i],after=components[i]))
    return dict(result, method="ram", cost=cost(best)/100, achieved=value)
