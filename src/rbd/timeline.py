"""Read-only series from one frozen block and its comparable snapshots."""
from bisect import bisect_left
from math import isclose

from pydantic import BaseModel, ConfigDict, Field

from rbd import engine


class Detection(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    values: list[float] = Field(min_length=3, max_length=500)
    hazard_lambda: float = Field(default=50, ge=2, le=10000)

    def analyze(self):
        if max(map(abs, self.values)) > 1e100:
            raise ValueError("Reveja a escala dos valores.")
        result = engine.bocpd(self.values, hazard_lambda=self.hazard_lambda)
        # With constant hazard the post-observation reset probability is H.
        # The detector uses a collapse of the most likely run length instead.
        result.pop("changepoint_probs", None)
        return result


def reading_name(v):
    return v["name"] + (" (" + v["unit"] + ")" if v.get("unit") else "")


def variable_series(variable, events, suffix):
    """Intervals use (start, stop]. Never extrapolate across gaps or downtime."""
    label = reading_name(variable)
    basis = variable["basis"]
    readings = variable["readings"]
    numbers = variable["kind"] == "numeric"
    points = []
    if basis == "fixed":
        return None
    if basis == "interval":
        stops = [r["stop"] for r in readings]
        for r in readings:
            points.append(dict(label=f'{r["start"]:g}–{r["stop"]:g} h', value=r["value"], actions=[]))
        for event in events:
            t = event.get("epoch")
            if t is None:
                continue
            i = bisect_left(stops, t)
            if i and isclose(stops[i-1], t, rel_tol=1e-12):
                i -= 1
            if i < len(stops) and readings[i]["start"] < t and not isclose(readings[i]["start"],t,rel_tol=1e-12):
                event["conditions"].append(f'{label} = {readings[i]["value"]}')
                if event["action"]:
                    points[i]["actions"].append(event["label"] + " · " + event["action"])
    else:
        lookup = {e["label"]: e for e in events}
        for r in sorted(readings, key=lambda x:(x["censored"], x["observation"])):
            key = ("C" if r["censored"] else "F") + str(r["observation"])
            event = lookup.get(key)
            if event:
                event["conditions"].append(f'{label} = {r["value"]}')
            points.append(dict(label=key,value=r["value"],actions=[event["action"]] if event and event["action"] else []))
            if r["censored"]:
                numbers = False  # failure and censor lists have no common chronology
    if numbers:
        for p in points:
            p["value"] = float(p["value"].replace(",", "."))
    return dict(label=label+suffix, points=points, numeric=numbers, axis=basis)


def samples(source, journal, shared, crow, suffix):
    events = []
    epoch = 0.
    recorded = journal.get("events", [])
    for i, time in enumerate(source.get("ttf") or []):
        epoch += time
        e = recorded[i] if i < len(recorded) else {}
        events.append(dict(label=f"F{i+1}",value=time,epoch=epoch if crow else None,
                           date=e.get("date_at"),code=e.get("code") or "",kind=e.get("kind"),
                           action=e.get("action") or "",cause=e.get("cause"),fef=e.get("fef"),
                           ttr=e.get("ttr"),notes=e.get("notes"),conditions=[]))
    failures = len(events)
    for i, time in enumerate(source.get("suspended") or []):
        events.append(dict(label=f"C{i+1}",value=time,action="",conditions=[]))
    streams, fixed = [], []
    for v in journal.get("variables", []) + shared:
        scope = " · sistema" if v["scope"]=="system" else suffix
        series = variable_series(v, events, scope)
        if series:
            streams.append(series)
        else:
            fixed.append(reading_name(v)+scope+" = "+v["readings"][0]["value"])
    return dict(label=("TBF" if crow else "TTF")+suffix+" (h)", axis="failures",
                numeric=True, points=events[:failures], censored=events[failures:],
                fixed=fixed, variables=streams)


def snapshots(rows, version):
    """Keep one observation per exposure/sample size, anchored to the selected version."""
    start = next((i for i,r in enumerate(rows) if r["id"] == version), None)
    if start is None:
        return []
    anchor = rows[start]
    keys = ("model","scenario","t","bx")
    seen, accepted = set(), []
    for r in rows[start:]:
        if any(r[k]!=anchor[k] for k in keys):
            continue
        # An edit, new action or recalculation alone is not another exposure.
        key = (r["failures"], r["censored"], r["exposure"])
        if key in seen:
            continue
        seen.add(key)
        accepted.append(r)
    return accepted[::-1]


def build(run, rows, version):
    inputs = run["inputs"]
    name = run["original"]
    block = next((b for gate in inputs["graph"]["gates"].values() for b in gate["children"]
                  if b.get("kind")=="block" and b["name"]==name), None)
    if block is None:
        raise ValueError("Bloco ausente na versão.")
    context = inputs["context"].get(inputs["system"], {})
    local = context.get("blocks", {}).get(name, {})
    shared = context.get("shared", [])
    modes = block.get("failure_modes") or []
    if modes:
        groups = [samples(m, local.get("modes",{}).get(m["name"],{}), shared, False, " · "+m["name"])
                  for m in modes]
    else:
        groups = [samples(block, local.get("journal",{}), shared,
                          block.get("model_type")=="repairable_crow" or block.get("repairable"), "")]
    return dict(groups=groups, versions=snapshots(rows, version))
