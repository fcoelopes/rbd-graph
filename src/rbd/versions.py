"""Immutable analytical runs. A single frozen graph serves every block in a run."""
import hashlib
import copy
import json
import math
import platform
import zlib
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from uuid import uuid4
from importlib.metadata import version

import numpy
import scipy
from pydantic import BaseModel, Field, ConfigDict

from rbd import engine


class Baseline(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=100)


_context = ContextVar("analysis_context", default=None)


@contextmanager
def capture():
    context = {}
    token = _context.set(context)
    try:
        yield context
    finally:
        _context.reset(token)


def capture_system(session, system):
    """Only collect contextual data during a persisted calculation."""
    context = _context.get()
    if context is None:
        return
    rows = session.run("""
        MATCH (s:System {name:$system})
        OPTIONAL MATCH (b:Block {system:$system})
        OPTIONAL MATCH (m:FailureMode {system:$system,block:b.name})
        RETURN s.covariates AS shared, b.name AS block, b.journal AS journal,
               b.repair_links AS links, m.name AS mode, m.journal AS mode_journal
    """, system=system)
    state = context[system] = {"blocks": {}, "shared": []}
    for row in rows:
        state["shared"] = json.loads(row["shared"] or "[]")
        if row["block"] is None:
            continue
        block = state["blocks"].setdefault(row["block"], {
            "journal": json.loads(row["journal"] or "{}"),
            "repair_links": row["links"] or [], "modes": {},
        })
        if row["mode_journal"]:
            block["modes"][row["mode"]] = json.loads(row["mode_journal"])


@lru_cache(maxsize=1)
def runtime():
    code = hashlib.sha256()
    for name in ("engine", "models", "confidence", "crow_inference", "growth", "ad_bootstrap", "versions"):
        code.update(Path(__file__).with_name(name+".py").read_bytes())
    return dict(engine=code.hexdigest(), python=platform.python_version(),
                numpy=numpy.__version__, scipy=scipy.__version__, pydantic=version("pydantic"))


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def freeze(system, raw, t, bx, curve, context, result):
    inputs = dict(system=system, graph=raw, t=t, bx=bx, curve=curve,
                  context=context, runtime=runtime(), schema=1)
    # Pydantic's JSON representation normalizes nonfinite diagnostics to null.
    return dict(inputs=copy.deepcopy(inputs), result=json.loads(result.model_dump_json()))


def summary(run, row):
    inputs, result = run["inputs"], run["result"]
    name = row["block"]
    block = next(b for b in result["blocks_nr"] + result["blocks_r"] if b["name"] == name)
    source = next((b for gate in inputs["graph"].get("gates", {}).values()
                   for b in gate["children"] if b.get("kind") == "block" and b["name"] == name), {})
    modes = source.get("failure_modes") or []
    samples = modes or [source]
    metrics = block["metrics"]
    crow = "beta" in metrics
    exposure = source.get("observation_end")
    if crow and exposure is None:
        exposure = math.fsum(source.get("ttf") or [])
    registered = run["inputs"]["context"].get(inputs["system"], {})
    details = registered.get("blocks", {}).get(name, {})
    journals = list(details.get("modes", {}).values()) if modes else [details.get("journal", {})]
    variables = len(registered.get("shared", [])) + sum(len(j.get("variables", [])) for j in journals)
    classified = sum(bool(e.get("kind")) for j in journals for e in j.get("events", []))
    actions = sum(bool(e.get("action")) for j in journals for e in j.get("events", []))
    return dict(variables=variables, classified=classified, actions=actions,
                model=block["model_type"], distribution=row["dist"], t=inputs["t"],
                bx=inputs["bx"], failures=sum(len(x.get("ttf") or []) for x in samples),
                censored=sum(len(x.get("suspended") or []) for x in samples),
                exposure=exposure, repairs=len(source.get("repair_times") or []),
                reliability=block["R_t"], system_r=result["R"], system_a=result["availability"],
                mttf=metrics.get("mttf_at_t" if crow else "mttf"),
                hazard=metrics.get("intensity_at_t" if crow else "hazard_t"), life=metrics.get("bx_life"),
                beta=metrics.get("beta"), rate=metrics.get("lambda_"), mttr=metrics.get("mttr"),
                availability=metrics.get("availability"), birnbaum=row["birnbaum_importance"],
                criticality=row["criticality_importance"], scenario=source.get("crow_scenario") if crow else None)


def store(tx, system, run):
    payload = encode(run)
    digest = hashlib.sha256(payload).hexdigest()
    # Lock the system before comparing against the most recent run.
    record = tx.run("""
        MATCH (s:System {name:$system})
        SET s._snapshot_lock=true REMOVE s._snapshot_lock
        WITH s WHERE coalesce(s.latest_digest,'') <> $digest
        SET s.latest_digest=$digest
        CREATE (s)-[:HAS_RUN]->(v:AnalysisVersion {
            id:$id, created:datetime(), digest:$digest, payload:$payload})
        RETURN v.id AS id
    """, system=system, id=str(uuid4()), digest=digest, payload=zlib.compress(payload)).single()
    return record["id"] if record else None


_SCOPE = """
    MATCH (s:System {name:$system})-[:HAS_RUN]->(v:AnalysisVersion)
          <-[:FROM_RUN]-(sn:Snapshot)<-[:HAS_SNAPSHOT]-(b:Block {system:$system,name:$block})
"""


def history(session, system, block):
    rows = session.run(_SCOPE + """
        RETURN v.id AS id, toString(v.created) AS created, sn.baseline AS baseline,
               sn.summary AS summary
        ORDER BY v.created DESC
    """, system=system, block=block)
    return [dict(id=r["id"], created=r["created"], baseline=r["baseline"],
                 **json.loads(r["summary"])) for r in rows]


def mark(session, system, block, version, label):
    row = session.run(_SCOPE + """
        WHERE v.id=$version
        SET b._baseline_lock=true REMOVE b._baseline_lock
        WITH b,sn
        WHERE sn.baseline IS NULL AND NOT EXISTS {
            MATCH (b)-[:HAS_SNAPSHOT]->(other:Snapshot) WHERE other.baseline_key=$key
        }
        SET sn.baseline=$label, sn.baseline_key=$key
        RETURN sn.baseline AS baseline
    """, system=system, block=block, version=version, label=label, key=label.casefold()).single()
    return row["baseline"] if row else None


def load(session, system, block, version):
    row = session.run(_SCOPE + """
        WHERE v.id=$version
        RETURN v.payload AS payload, v.digest AS digest, sn.original_name AS original
    """, system=system, block=block, version=version).single()
    if not row:
        return None
    payload = zlib.decompress(row["payload"])
    if hashlib.sha256(payload).hexdigest() != row["digest"]:
        raise ValueError("Falha de integridade na versão.")
    return dict(**json.loads(payload), original=row["original"], digest=row["digest"])


def equivalent(a, b):
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    if type(a) in (int, float) and type(b) in (int, float):
        return math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-12)
    return a == b


def replay(run):
    args = run["inputs"]
    if args["schema"] != 1:
        raise ValueError("Formato de snapshot incompatível.")
    result = engine.calc(args["system"], args["graph"], args["t"], bx=args["bx"], curve_ts=args["curve"])
    current = json.loads(result.model_dump_json())
    return dict(matches=equivalent(run["result"], current), same_runtime=args["runtime"] == runtime(),
                result=current)
