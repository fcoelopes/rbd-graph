"""Explicit event identities layered on the original ordered samples."""
import hashlib
import json
import math
from datetime import date
from typing import Literal
from uuid import UUID, uuid5, NAMESPACE_URL

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rbd import db
from rbd.models import infer_block_model_type, infer_repair_process


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Event(Record):
    id: UUID
    time: float = Field(gt=0)
    date_at: date | None = None
    ttr: float | None = Field(default=None, gt=0)
    code: str = Field(default="", max_length=80, pattern=r"^[^;\t\r\n]*$")
    cause: str = Field(default="", max_length=500)
    action: str = Field(default="", max_length=300)
    kind: Literal["", "A", "BC", "BD"] = ""
    fef: float | None = Field(default=None, ge=0, le=1)
    notes: str = Field(default="", max_length=1000)


class Reading(Record):
    value: str = Field(min_length=1, max_length=160)
    start: float | None = Field(default=None, ge=0)
    stop: float | None = Field(default=None, gt=0)
    observation: int | None = Field(default=None, gt=0)
    censored: bool = False


class Variable(Record):
    name: str = Field(min_length=1, max_length=80)
    unit: str = Field(default="", max_length=30)
    scope: Literal["local", "system"]
    kind: Literal["numeric", "category", "binary"]
    basis: Literal["fixed", "observation", "interval"]
    readings: list[Reading] = Field(min_length=1, max_length=50000)

    @model_validator(mode="after")
    def check(self):
        seen = set()
        last = 0
        for r in self.readings:
            if self.kind == "numeric" and not math.isfinite(float(r.value.replace(",", "."))):
                raise ValueError("Valor numérico inválido.")
            if self.kind == "binary" and r.value not in ("0", "1"):
                raise ValueError("Variável binária aceita 0 ou 1.")
            if self.basis == "interval":
                if r.start is None or r.stop is None or r.start < last or r.stop <= r.start:
                    raise ValueError("Intervalos devem estar em ordem, sem sobreposição.")
                last = r.stop
            elif r.start is not None or r.stop is not None:
                raise ValueError("Início e fim são exclusivos de intervalos.")
            if self.basis == "observation":
                key = r.censored, r.observation
                if self.scope == "system" or not r.observation or key in seen:
                    raise ValueError("Use observações locais distintas.")
                seen.add(key)
            elif r.observation is not None or r.censored:
                raise ValueError("Referência de observação indevida.")
        if self.basis == "fixed" and len(self.readings) != 1:
            raise ValueError("Informe um único valor fixo.")
        return self


class Journal(Record):
    revision: str
    events: list[Event] = Field(max_length=100000)
    variables: list[Variable] = Field(max_length=200)

    @model_validator(mode="after")
    def validate_links(self):
        if len({e.id for e in self.events}) != len(self.events):
            raise ValueError("ID de ocorrência repetido.")
        catalog = {}
        for e in self.events:
            if e.fef is not None and e.kind != "BD":
                raise ValueError("FEF só se aplica a BD.")
            if e.kind:
                if not e.code:
                    raise ValueError("Informe o modo para classificar a falha.")
                kind, fef = catalog.get(e.code, (e.kind, None))
                if kind != e.kind or (fef is not None and e.fef not in (None, fef)):
                    raise ValueError("Classe e FEF devem ser coerentes por modo.")
                catalog[e.code] = kind, e.fef if e.fef is not None else fef
        if len({(v.scope, v.name.casefold()) for v in self.variables}) != len(self.variables):
            raise ValueError("Nome de covariável repetido no mesmo escopo.")
        return self


class Conflict(Exception):
    pass


def read_state(row, target):
    version = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
    stored = json.loads(row["journal"] or "{}")
    events = stored.get("events", [])
    if [e["time"] for e in events] != row["times"][:len(events)]:
        raise Conflict("Os tempos diferem do histórico. Confira os vínculos antes de salvar.")
    for i in range(len(events), len(row["times"])):
        events.append(dict(id=uuid5(NAMESPACE_URL, f"{target}/{i}"), time=row["times"][i]))
    return Journal(revision=version, events=events,
                   variables=stored.get("variables", []) + json.loads(row["shared"] or "[]"))


def changes(row, old, new):
    if old.revision != new.revision:
        raise Conflict("Histórico alterado. Reabra o registro antes de salvar.")
    if [e.id for e in old.events] != [e.id for e in new.events[:len(old.events)]]:
        raise Conflict("Preserve a ordem e os identificadores das ocorrências.")
    times = [e.time for e in new.events]
    if row["end"] is not None and math.fsum(times) > row["end"] * (1 + 1e-12):
        raise ValueError("Atualize a exposição total antes de registrar esta falha.")
    for v in new.variables:
        if v.basis == "observation":
            for r in v.readings:
                if r.observation > len(row["suspended"] if r.censored else times):
                    raise ValueError(f"{v.name} aponta para observação inexistente.")
    # Parallel repair IDs leave legacy and bulk-appended samples unassigned.
    previous = row["links"] or []
    if len(previous) > len(row["repairs"]):
        raise Conflict("Revise o histórico de reparos.")
    previous = previous + [""] * (len(row["repairs"]) - len(previous))
    linked = {str(e.id): e.ttr for e in new.events if e.ttr is not None}
    foreign = set(previous) - {str(e.id) for e in old.events} - {""}
    if any(str(e.id) in foreign for e in new.events):
        raise Conflict("Ocorrência já vinculada em outro modo.")
    links, repairs = [], []
    for key, time in zip(previous, row["repairs"]):
        if not key or key in foreign or key in linked:
            links.append(key)
            repairs.append(linked.pop(key, time))
    links.extend(linked)
    repairs.extend(linked.values())
    if any(links) and row["model"] in ("non_repairable", "failure_modes"):
        raise ValueError("Este bloco não admite tempos de reparo.")
    data = new.model_dump(mode="json")
    local = [v for v in data["variables"] if v["scope"] == "local"]
    shared = [v for v in data["variables"] if v["scope"] == "system"]
    protected = max((r.observation for v in new.variables for r in v.readings if r.censored), default=0)
    return dict(times=times, repairs=repairs, protected=protected,
                process=infer_repair_process(model_type=row["model"], repair_times=repairs),
                journal=json.dumps(dict(events=data["events"], variables=local)),
                shared=json.dumps(shared), links=links if any(links) else None,
                linked_ids=[str(e.id) for e in new.events if e.ttr is not None])


def access(system, block, mode=None, body=None):
    target = "MATCH (x:FailureMode {system:$system, block:$block, name:$mode})" if mode else "WITH s,b,b AS x"
    lock = "SET s._editing = true REMOVE s._editing SET b._editing = true REMOVE b._editing SET x._editing = true REMOVE x._editing" if body else ""
    params = dict(system=system, block=block, mode=mode)
    match = "MATCH (s:System {name:$system}), (b:Block {system:$system, name:$block}) " + target
    with db.session() as session, session.begin_transaction() as tx:
        result = tx.run(match + " " + lock + """
            RETURN x.journal AS journal, s.covariates AS shared, b.repair_links AS links,
                coalesce(x.ttf,[]) AS times, coalesce(x.suspended,[]) AS suspended,
                coalesce(b.repair_times,[]) AS repairs, b.observation_end AS end,
                b.model_type AS model, b.repairable AS repairable,
                EXISTS { MATCH (:FailureMode {system:$system, block:$block}) } AS has_modes
        """, **params).single()
        if not result:
            raise LookupError
        row = dict(result)
        row["model"] = infer_block_model_type(
            model_type=row["model"], repairable=row["repairable"], repair_times=row["repairs"],
            failure_modes=[True] if row["has_modes"] else [],
        )
        if bool(mode) != (row["model"] in ("failure_modes", "repairable_failure_modes")):
            raise ValueError("Selecione o modo de falha correspondente.")
        old = read_state(row, json.dumps(params))
        if not body:
            return old
        values = changes(row, old, body)
        tx.run(match + """
            SET x.ttf=$times, x.journal=$journal, x.linked_ids=$linked_ids, x.protected_count=size($times),
                x.protected_censored=$protected, s.covariates=$shared,
                b.repair_times=$repairs, b.repair_links=$links, b.repair_process=$process
        """, **params, **values).consume()
        if mode and values["times"] != row["times"]:
            tx.run(match + " REMOVE x.prior_params, x.prior_dist, x.prior_n", **params).consume()
        tx.commit()
