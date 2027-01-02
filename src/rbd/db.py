"""
db.py — Queries Cypher. Sem lógica de negócio.
"""
from __future__ import annotations

import json
from contextlib import contextmanager

from neo4j import GraphDatabase, Driver

from rbd.models import infer_block_model_type, infer_failure_process, infer_repair_process
from rbd import versions
from rbd.snapshots import normalize_snapshot, require_snapshot


_driver: Driver | None = None


def init(uri: str, user: str, password: str):
    global _driver
    _driver = GraphDatabase.driver(
        uri, auth=(user, password),
        connection_timeout=10, connection_acquisition_timeout=30,
        max_connection_lifetime=3600,
    )


def close():
    if _driver:
        _driver.close()


@contextmanager
def session():
    if _driver is None:
        raise RuntimeError("Driver não inicializado. Chame db.init() primeiro.")
    with _driver.session() as s:
        yield s


def setup_constraints():
    with session() as s:
        s.run("""
            CREATE CONSTRAINT system_name IF NOT EXISTS
            FOR (s:System) REQUIRE s.name IS UNIQUE
        """)
        s.run("""
            CREATE CONSTRAINT system_id IF NOT EXISTS
            FOR (s:System) REQUIRE s.id IS UNIQUE
        """)
        s.run("""
            CREATE INDEX block_system IF NOT EXISTS
            FOR (b:Block) ON (b.system)
        """)
        s.run("""
            CREATE INDEX gate_system IF NOT EXISTS
            FOR (g:Gate) ON (g.system)
        """)


# ─────────────────────────────────────────────────────────────────────────────
# SYSTEMS
# ─────────────────────────────────────────────────────────────────────────────

def create_system(name: str, owner: str | None = None) -> dict:
    with session() as s:
        result = s.run("""
            OPTIONAL MATCH (stale:System {name: $name})
            WITH [node IN collect(stale)
                  WHERE node IS NOT NULL AND coalesce(node.active, false) = false] AS stale_systems,
                 datetime() AS archived_at,
                 timestamp() AS archived_ts
            FOREACH (stale IN stale_systems |
                SET stale.original_name = coalesce(stale.original_name, stale.name),
                    stale.name          = $name + '__archived__' + toString(archived_ts) + '__' + elementId(stale),
                    stale.active        = false,
                    stale.archived_at   = archived_at
            )
            CREATE (s:System {
                id:         randomUUID(),
                name:       $name,
                owner:      $owner,
                active:     true,
                created_at: datetime()
            })
            RETURN s.id AS id, s.name AS name
        """, name=name, owner=owner)
        return dict(result.single())


def list_systems(owner: str | None = None) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (s:System)
            WHERE coalesce(s.active, true) = true
              AND ($owner IS NULL OR s.owner = $owner)
            SET s.id = coalesce(s.id, randomUUID())
            RETURN s.id AS id, s.name AS name
            ORDER BY s.name
        """, owner=owner)
        return [dict(r) for r in result]


def system_owned_by(name: str, owner: str) -> bool:
    with session() as s:
        result = s.run("""
            MATCH (sys:System {name: $name})
            WHERE coalesce(sys.active, true) = true
              AND sys.owner = $owner
            RETURN count(sys) AS n
        """, name=name, owner=owner)
        return result.single()["n"] > 0


def update_system(name: str, new_name: str) -> dict | None:
    with session() as s:
        result = s.run("""
            MATCH (sys:System {name: $name})
            WHERE coalesce(sys.active, true) = true
            SET sys.id = coalesce(sys.id, randomUUID()),
                sys.name = $new_name
            WITH sys
            OPTIONAL MATCH (b:Block {system: $name})
            SET b.system = $new_name
            WITH sys
            OPTIONAL MATCH (fm:FailureMode {system: $name})
            SET fm.system = $new_name
            WITH sys
            OPTIONAL MATCH (g:Gate {system: $name})
            SET g.system = $new_name
            RETURN sys.id AS id, sys.name AS name
        """, name=name, new_name=new_name)
        record = result.single()
        return dict(record) if record else None


def system_exists(name: str) -> bool:
    with session() as s:
        result = s.run("""
            MATCH (s:System {name: $name})
            WHERE coalesce(s.active, true) = true
            RETURN count(s) AS n
        """, name=name)
        return result.single()["n"] > 0


def delete_system(name: str):
    with session() as s:
        s.run("""
            MATCH (s:System {name: $name})
            WHERE coalesce(s.active, true) = true
            WITH s,
                 $name + '__archived__' + toString(timestamp()) AS archived_name,
                 datetime() AS archived_at
            OPTIONAL MATCH (b:Block {system: $name})
            OPTIONAL MATCH (b)-[:HAS_SNAPSHOT]->(sn:Snapshot)
            OPTIONAL MATCH (fm:FailureMode {system: $name})
            OPTIONAL MATCH (g:Gate  {system: $name})
            WITH s, archived_name, archived_at,
                 collect(DISTINCT b) AS blocks,
                 collect(DISTINCT sn) AS snapshots,
                 collect(DISTINCT fm) AS failure_modes,
                 collect(DISTINCT g) AS gates
            SET s.original_name = coalesce(s.original_name, s.name),
                s.name          = archived_name,
                s.active        = false,
                s.archived_at   = archived_at
            FOREACH (b IN blocks |
                SET b.original_system = coalesce(b.original_system, b.system),
                    b.system          = archived_name,
                    b.active          = false,
                    b.archived_at     = archived_at
            )
            FOREACH (sn IN snapshots |
                SET sn.active      = false,
                    sn.archived_at = archived_at
            )
            FOREACH (fm IN failure_modes |
                SET fm.original_system = coalesce(fm.original_system, fm.system),
                    fm.system          = archived_name,
                    fm.active          = false,
                    fm.archived_at     = archived_at
            )
            FOREACH (g IN gates |
                SET g.original_system = coalesce(g.original_system, g.system),
                    g.system          = archived_name,
                    g.active          = false,
                    g.archived_at     = archived_at
            )
        """, name=name)


def get_canvas(system: str) -> dict:
    with session() as s:
        result = s.run("""
            MATCH (sys:System {name: $system})
            WHERE coalesce(sys.active, true) = true
            RETURN sys.ui_layout AS ui_layout
        """, system=system)
        record = result.single()
        if not record or not record["ui_layout"]:
            return {"version": 1, "nodes": [], "edges": [], "viewport": None}
        try:
            data = json.loads(record["ui_layout"])
        except (TypeError, json.JSONDecodeError):
            return {"version": 1, "nodes": [], "edges": [], "viewport": None}
        return {
            "version": int(data.get("version") or 1),
            "interpretation": data.get("interpretation") or "canvas",
            "nodes": list(data.get("nodes") or []),
            "edges": list(data.get("edges") or []),
            "viewport": data.get("viewport"),
        }


def save_canvas(system: str, canvas: dict) -> None:
    with session() as s:
        s.run("""
            MATCH (sys:System {name: $system})
            WHERE coalesce(sys.active, true) = true
            SET sys.ui_layout = $ui_layout,
                sys.ui_layout_updated_at = datetime()
        """, system=system, ui_layout=json.dumps(canvas, separators=(",", ":")))


# ─────────────────────────────────────────────────────────────────────────────
# BLOCKS
# ─────────────────────────────────────────────────────────────────────────────

def create_block(system: str, name: str, ttf: list[float],
                 suspended: list[float] | None = None,
                 repairable: bool = False, repair_times: list[float] | None = None,
                 failure_process: str | None = None,
                 repair_process: str | None = None,
                 repair_policy: str = "perfect_repair",
                 repair_effectiveness_q: float = 0.0,
                 feasibility: float = 0.5, r_max: float = 1.0,
                 custo_pmm: float | None = None, codigo_bom: str | None = None,
                 model_type: str | None = None,
                 corrective_cost: float | None = None,
                 observation_end: float | None = None, crow_scenario: str = "operational"):
    repair_times = repair_times or []
    model_type = infer_block_model_type(
        model_type=model_type,
        repairable=repairable,
        repair_times=repair_times,
    )
    failure_process = failure_process or infer_failure_process(model_type=model_type)
    repair_process = repair_process or infer_repair_process(
        model_type=model_type,
        repairable=repairable,
        repair_times=repair_times,
    )
    with session() as s:
        s.run("""
            CREATE (:Block {
                name:         $name,
                system:       $system,
                model_type:   $model_type,
                failure_process: $failure_process,
                repair_process:  $repair_process,
                ttf:          $ttf,
                suspended:    $suspended,
                repairable:   $repairable,
                repair_times: $repair_times,
                observation_end: $observation_end, crow_scenario: $crow_scenario,
                repair_policy: $repair_policy,
                repair_effectiveness_q: $repair_effectiveness_q,
                feasibility:  $feasibility,
                r_max:        $r_max,
                custo_pmm:    $custo_pmm,
                corrective_cost: $corrective_cost,
                codigo_bom:   $codigo_bom
            })
        """, name=name, system=system, model_type=model_type, ttf=ttf,
             failure_process=failure_process, repair_process=repair_process,
             suspended=suspended or [],
             repairable=repairable, repair_times=repair_times, observation_end=observation_end, crow_scenario=crow_scenario,
             repair_policy=repair_policy, repair_effectiveness_q=repair_effectiveness_q,
             feasibility=feasibility, r_max=r_max,
             custo_pmm=custo_pmm, codigo_bom=codigo_bom,
             corrective_cost=corrective_cost)


def set_lifetime_distribution(system: str, block: str, distribution: str | None,
                              mode: str | None = None) -> bool:
    """Store a family override; None restores legacy automatic selection."""
    with session() as s:
        if mode is None:
            result = s.run("""
                MATCH (b:Block {system: $system, name: $block})
                SET b.selected_distribution = $distribution
                RETURN count(b) AS n
            """, system=system, block=block, distribution=distribution)
        else:
            result = s.run("""
                MATCH (fm:FailureMode {system: $system, block: $block, name: $mode})
                SET fm.selected_distribution = $distribution
                RETURN count(fm) AS n
            """, system=system, block=block, mode=mode, distribution=distribution)
        return bool(result.single()["n"])


def update_block_corrective_cost(system: str, name: str, corrective_cost: float) -> None:
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b.corrective_cost = $corrective_cost
        """, name=name, system=system, corrective_cost=corrective_cost)


def update_block_cost(system: str, name: str, custo_pmm: float, codigo_bom: str | None = None):
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b.custo_pmm  = $custo_pmm,
                b.codigo_bom = $codigo_bom
        """, name=name, system=system, custo_pmm=custo_pmm, codigo_bom=codigo_bom)




def update_block_feasibility(system: str, name: str, feasibility: float) -> None:
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b.feasibility = $feasibility
        """, name=name, system=system, feasibility=feasibility)


def update_block(system: str, name: str, data: dict) -> dict:
    new_name = data.get("name") or name
    fields = {key: value for key, value in data.items() if key != "name"}
    # Legacy clients omit this field. Only an explicit null clears an existing end.
    fields["preserve_end"] = "observation_end" not in data and data.get("model_type") == "repairable_crow"
    fields.setdefault("observation_end", None)
    fields.setdefault("crow_scenario", None)
    with session() as s:
        result = s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b._editing=true REMOVE b._editing
            WITH b
            WHERE (NOT $preserve_end OR b.observation_end IS NULL OR
                  reduce(t=0.0, dt IN $ttf | t+dt) <= b.observation_end * (1 + 1e-12)
            )
              AND (b.protected_count IS NULL OR
                   ($ttf[..b.protected_count] = coalesce(b.ttf,[])[..b.protected_count] AND
                    $suspended[..b.protected_censored] = coalesce(b.suspended,[])[..b.protected_censored]))
              AND (b.repair_links IS NULL OR ($repair_times[..size(b.repair_links)] =
                   b.repair_times[..size(b.repair_links)] AND $model_type = coalesce(b.model_type,$model_type)))
            SET b.name = $new_name,
                b.model_type = $model_type,
                b.failure_process = $failure_process,
                b.repair_process = $repair_process,
                b.ttf = $ttf,
                b.suspended = $suspended,
                b.repairable = $repairable,
                b.repair_times = $repair_times,
                b.crow_scenario = coalesce($crow_scenario, b.crow_scenario, 'operational'),
                b.observation_end = CASE WHEN $preserve_end THEN b.observation_end ELSE $observation_end END,
                b.repair_policy = $repair_policy,
                b.repair_effectiveness_q = $repair_effectiveness_q,
                b.feasibility = $feasibility,
                b.r_max = $r_max,
                b.custo_pmm = $custo_pmm,
                b.corrective_cost = $corrective_cost,
                b.codigo_bom = $codigo_bom
            WITH b
            OPTIONAL MATCH (fm:FailureMode {block: $name, system: $system})
            SET fm.block = $new_name
            WITH b
            OPTIONAL MATCH (sn:Snapshot {block: $name, system: $system})
            SET sn.block = $new_name
            WITH b
            RETURN b.name AS name, b.ttf AS ttf,
                   b.model_type AS model_type,
                   b.observation_end AS observation_end,
                   coalesce(b.crow_scenario, 'operational') AS crow_scenario,
                   b.failure_process AS failure_process,
                   b.repair_process AS repair_process,
                   coalesce(b.suspended, []) AS suspended,
                   b.repairable AS repairable,
                   coalesce(b.repair_times, []) AS repair_times,
                   coalesce(b.repair_policy, 'perfect_repair') AS repair_policy,
                   coalesce(b.repair_effectiveness_q, 0.0) AS repair_effectiveness_q,
                   b.feasibility AS feasibility,
                   b.r_max AS r_max,
                   b.custo_pmm AS custo_pmm,
                   b.corrective_cost AS corrective_cost,
                   b.codigo_bom AS codigo_bom,
                   b.selected_distribution AS selected_distribution,
                   b.system AS system
        """, name=name, new_name=new_name, system=system, **fields)
        record = result.single()
        return dict(record) if record else {}


def append_block_ttf(system: str, name: str, new_ttf: list[float]) -> dict:
    """Acrescenta novos TTFs ao histórico direto de um bloco."""
    with session() as s:
        result = s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b._append_lock = true
            REMOVE b._append_lock
            WITH b, coalesce(b.ttf, []) + $new_ttf AS times
            WHERE b.observation_end IS NULL OR
                  reduce(t=0.0, dt IN times | t+dt) <= b.observation_end * (1 + 1e-12)
            SET b.ttf = times
            RETURN b.name AS name, b.ttf AS ttf,
                   b.model_type AS model_type,
                   b.observation_end AS observation_end,
                   coalesce(b.crow_scenario, 'operational') AS crow_scenario,
                   b.failure_process AS failure_process,
                   b.repair_process AS repair_process,
                   coalesce(b.suspended, []) AS suspended,
                   b.repairable AS repairable,
                   coalesce(b.repair_times, []) AS repair_times,
                   coalesce(b.repair_policy, 'perfect_repair') AS repair_policy,
                   coalesce(b.repair_effectiveness_q, 0.0) AS repair_effectiveness_q,
                   b.feasibility AS feasibility,
                   b.r_max AS r_max,
                   b.custo_pmm AS custo_pmm,
                   b.corrective_cost AS corrective_cost,
                   b.codigo_bom AS codigo_bom,
                   b.selected_distribution AS selected_distribution,
                   b.system AS system
        """, name=name, system=system, new_ttf=new_ttf)
        record = result.single()
        if not record:
            return {}
        data = dict(record)
        _infer_block_fields(data)
        return data


def append_block_suspended(system: str, name: str, new_suspended: list[float]) -> dict:
    """Acrescenta suspensões ao histórico do bloco sem sobrescrever as anteriores."""
    with session() as s:
        result = s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b.suspended = coalesce(b.suspended, []) + $new_suspended
            RETURN b.name AS name, coalesce(b.ttf, []) AS ttf,
                   b.model_type AS model_type,
                   b.observation_end AS observation_end,
                   coalesce(b.crow_scenario, 'operational') AS crow_scenario,
                   b.failure_process AS failure_process,
                   b.repair_process AS repair_process,
                   b.suspended AS suspended,
                   b.repairable AS repairable,
                   coalesce(b.repair_times, []) AS repair_times,
                   coalesce(b.repair_policy, 'perfect_repair') AS repair_policy,
                   coalesce(b.repair_effectiveness_q, 0.0) AS repair_effectiveness_q,
                   b.feasibility AS feasibility,
                   b.r_max AS r_max,
                   b.custo_pmm AS custo_pmm,
                   b.corrective_cost AS corrective_cost,
                   b.codigo_bom AS codigo_bom,
                   b.selected_distribution AS selected_distribution,
                   b.system AS system
        """, name=name, system=system, new_suspended=new_suspended)
        record = result.single()
        if not record:
            return {}
        data = dict(record)
        _infer_block_fields(data)
        return data


def save_catalog(system: str, name: str, catalog: dict) -> bool:
    # Take a write lock before checking the version to prevent lost updates.
    with session() as s:
        result = s.run("""
            MATCH (b:Block {system:$system, name:$name})
            SET b._catalog_lock = true
            REMOVE b._catalog_lock
            WITH b WHERE coalesce(b.catalog_revision, 0) = $revision
            SET b.catalog_revision = $revision + 1, b.improvement_catalog = $payload
            RETURN b.name AS name
        """, system=system, name=name, revision=catalog["revision"],
                       payload=json.dumps({**catalog, "revision": catalog["revision"] + 1}))
        return result.single() is not None


def list_blocks(system: str) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (b:Block {system: $system})
            OPTIONAL MATCH (fm:FailureMode {block: b.name, system: $system})
            RETURN b.name AS name, b.ttf AS ttf,
                   b.model_type AS model_type,
                   b.observation_end AS observation_end,
                   coalesce(b.crow_scenario, 'operational') AS crow_scenario,
                   b.failure_process AS failure_process,
                   b.repair_process AS repair_process,
                   coalesce(b.suspended, []) AS suspended,
                   b.repairable AS repairable,
                   b.repair_times AS repair_times, b.feasibility AS feasibility,
                   coalesce(b.repair_policy, 'perfect_repair') AS repair_policy,
                   coalesce(b.repair_effectiveness_q, 0.0) AS repair_effectiveness_q,
                   b.r_max AS r_max,
                   b.custo_pmm AS custo_pmm,
                   b.corrective_cost AS corrective_cost,
                   b.codigo_bom AS codigo_bom,
                   b.selected_distribution AS selected_distribution,
                   b.system AS system,
                   b.improvement_catalog AS catalog_json,
                   count(fm) AS failure_mode_count
            ORDER BY b.name
        """, system=system)
        rows = []
        for r in result:
            data = dict(r)
            failure_mode_count = int(data.pop("failure_mode_count") or 0)
            data["catalog"] = json.loads(data.pop("catalog_json", None) or "{}")
            _infer_block_fields(data, failure_modes=[None] * failure_mode_count)
            rows.append(data)
        return rows


def block_exists(system: str, name: str) -> bool:
    with session() as s:
        result = s.run("""
            MATCH (b:Block {name: $name, system: $system})
            RETURN count(b) AS n
        """, name=name, system=system)
        return result.single()["n"] > 0


def delete_block(system: str, name: str) -> None:
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $name, system: $system})
            OPTIONAL MATCH (fm:FailureMode {block: $name, system: $system})
            OPTIONAL MATCH (b)-[:HAS_SNAPSHOT]->(sn:Snapshot)
            WITH b, collect(DISTINCT fm) AS failure_modes, collect(DISTINCT sn) AS snapshots
            DETACH DELETE b
            FOREACH (fm IN failure_modes | DETACH DELETE fm)
            FOREACH (sn IN snapshots | DETACH DELETE sn)
        """, name=name, system=system)


def connect_block_to_gate(system: str, block: str, gate: str, position: int | None = None):
    """Conecta ou move um bloco; um componente tem um único gate pai."""
    with session() as s:
        def work(tx):
            tx.run("""
                MATCH (b:Block {name: $block, system: $system})-[old:INPUT]->(previous:Gate {system: $system})
                WHERE previous.name <> $gate
                DELETE old
            """, system=system, block=block, gate=gate).consume()
            tx.run("""
                MATCH (b:Block {name: $block, system: $system})
                MATCH (g:Gate {name: $gate, system: $system})
                MERGE (b)-[rel:INPUT]->(g)
                ON CREATE SET rel.position = $position
            """, system=system, block=block, gate=gate, position=position).consume()
        s.execute_write(work)


# ─────────────────────────────────────────────────────────────────────────────
# FAILURE MODES
# ─────────────────────────────────────────────────────────────────────────────

def create_failure_mode(system: str, block: str, name: str,
                        ttf: list[float], suspended: list[float] | None = None):
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $block, system: $system})
            CREATE (fm:FailureMode {
                name:      $name,
                block:     $block,
                system:    $system,
                ttf:       $ttf,
                suspended: $suspended
            })
            CREATE (fm)-[:MODE_OF]->(b)
            WITH b, b.model_type = 'repairable_failure_modes' AS is_repairable_modes
            SET b.model_type = CASE
                    WHEN is_repairable_modes THEN 'repairable_failure_modes'
                    ELSE 'failure_modes'
                END,
                b.failure_process = 'competing_modes',
                b.repair_process = CASE
                    WHEN is_repairable_modes
                    THEN coalesce(b.repair_process, 'fallback_1h')
                    ELSE 'none'
                END
        """, system=system, block=block, name=name,
             ttf=ttf, suspended=suspended or [])


def list_failure_modes(system: str, block: str) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (fm:FailureMode {block: $block, system: $system})
            RETURN fm.name      AS name,
                   fm.ttf       AS ttf,
                   coalesce(fm.suspended, []) AS suspended,
                   fm.block     AS block,
                   fm.system    AS system,
                   fm.selected_distribution AS selected_distribution
            ORDER BY fm.name
        """, system=system, block=block)
        return [dict(r) for r in result]


def failure_mode_exists(system: str, block: str, name: str) -> bool:
    with session() as s:
        result = s.run("""
            MATCH (fm:FailureMode {name: $name, block: $block, system: $system})
            RETURN count(fm) AS n
        """, name=name, block=block, system=system)
        return result.single()["n"] > 0


def update_failure_mode(system: str, block: str, name: str, new_name: str,
                        ttf: list[float], suspended: list[float]) -> dict:
    with session() as s:
        result = s.run("""
            MATCH (fm:FailureMode {name: $name, block: $block, system: $system})
            SET fm._editing=true REMOVE fm._editing
            WITH fm
            WHERE fm.protected_count IS NULL OR
                ($ttf[..fm.protected_count] = fm.ttf[..fm.protected_count] AND
                 $suspended[..fm.protected_censored] = coalesce(fm.suspended,[])[..fm.protected_censored])
            SET fm.name = $new_name,
                fm.ttf = $ttf,
                fm.suspended = $suspended,
                fm.prior_params = null,
                fm.prior_dist = null,
                fm.prior_n = null
            RETURN fm.name AS name, fm.ttf AS ttf,
                   fm.suspended AS suspended, fm.block AS block, fm.system AS system,
                   fm.selected_distribution AS selected_distribution
        """, system=system, block=block, name=name, new_name=new_name,
             ttf=ttf, suspended=suspended)
        record = result.single()
        return dict(record) if record else {}


def delete_failure_mode(system: str, block: str, name: str):
    with session() as s:
        s.run("""
            MATCH (fm:FailureMode {name: $name, block: $block, system: $system})
            MATCH (b:Block {name:$block, system:$system})
            SET b._editing=true REMOVE b._editing
            WITH fm,b,[id IN b.repair_links |
                CASE WHEN id IN coalesce(fm.linked_ids,[]) THEN '' ELSE id END] AS remaining
            SET b.repair_links=CASE WHEN any(id IN remaining WHERE id <> '') THEN remaining ELSE null END
            DETACH DELETE fm
        """, name=name, block=block, system=system)


def append_failure_mode_ttf(system: str, block: str, name: str, new_ttf: list[float]):
    """Acrescenta novos TTFs ao histórico existente do modo de falha."""
    with session() as s:
        s.run("""
            MATCH (fm:FailureMode {name: $name, block: $block, system: $system})
            SET fm.ttf = fm.ttf + $new_ttf
        """, name=name, block=block, system=system, new_ttf=new_ttf)


# ─────────────────────────────────────────────────────────────────────────────
# SNAPSHOTS
# ─────────────────────────────────────────────────────────────────────────────

def save_snapshots(system: str, block_results: list[dict]) -> bool:
    if not block_results:
        return False
    run = block_results[0].get("_run")
    with session() as s, s.begin_transaction() as tx:
        version = versions.store(tx, system, run) if run else None
        if run and not version:
            return False
        rows = []
        for raw in block_results:
            b = require_snapshot(raw)
            props = dict(
                t=b["t_analise"], bx=b["bx"], R_t=b["R_componente"], F_t=b["F_t"],
                mttf=b["mttf"], bx_life=b["bx_life"], hazard_t=b["hazard_t"],
                birnbaum_importance=b["birnbaum_importance"],
                criticality_importance=b["criticality_importance"],
                R_equipamento=b["R_equipamento"], R_sistema=b["R_sistema"],
                dist=b["dist"], ad_warn=b["ad_warn"], beta_crow=b["beta_crow"],
                bayesian=b["bayesian"], original_name=b["block"],
            )
            if run:
                props["summary"] = json.dumps(versions.summary(run, raw), allow_nan=False)
            rows.append(dict(block=b["block"], props=props))
        tx.run("""
            UNWIND $rows AS row
            MATCH (blk:Block {name:row.block, system:$system})
            CREATE (blk)-[:HAS_SNAPSHOT]->(sn:Snapshot)
            SET sn = row.props, sn.timestamp = datetime()
            WITH sn
            MATCH (:System {name:$system})-[:HAS_RUN]->(v:AnalysisVersion {id:$version})
            CREATE (sn)-[:FROM_RUN]->(v)
        """, system=system, version=version, rows=rows).consume()
        tx.commit()
        return True


def list_snapshots(system: str, block: str) -> list[dict]:
    """Lista snapshots de um bloco ordenados por timestamp."""
    with session() as s:
        result = s.run("""
            MATCH (:Block {name: $block, system: $system})-[:HAS_SNAPSHOT]->(sn:Snapshot)
            RETURN
                toString(sn.timestamp)      AS time,
                $block                      AS block,
                sn.t                        AS t_analise,
                sn.bx                       AS bx,
                sn.R_t                      AS R_componente,
                sn.R_equipamento            AS R_equipamento,
                sn.R_sistema                AS R_sistema,
                sn.F_t                      AS F_t,
                sn.mttf                     AS mttf,
                sn.bx_life                  AS bx_life,
                sn.hazard_t                 AS hazard_t,
                sn.birnbaum_importance      AS birnbaum_importance,
                sn.criticality_importance   AS criticality_importance,
                sn.beta_crow                AS beta_crow,
                sn.bayesian                 AS bayesian,
                sn.dist                     AS dist,
                sn.ad_warn                  AS ad_warn
            ORDER BY sn.timestamp ASC
        """, block=block, system=system)
        return [normalize_snapshot(dict(r)) for r in result]
# GATES
# ─────────────────────────────────────────────────────────────────────────────

def create_gate(system: str, name: str, gate_type: str, k: int = 1):
    with session() as s:
        s.run("""
            CREATE (:Gate {name: $name, system: $system, type: $type, k: $k})
        """, name=name, system=system, type=gate_type, k=k)


def list_gates(system: str) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (g:Gate {system: $system})
            RETURN g.name AS name, g.type AS type, g.k AS k, g.system AS system
            ORDER BY g.name
        """, system=system)
        return [dict(r) for r in result]


def gate_exists(system: str, name: str) -> bool:
    with session() as s:
        result = s.run("""
            MATCH (g:Gate {name: $name, system: $system})
            RETURN count(g) AS n
        """, name=name, system=system)
        return result.single()["n"] > 0


def update_gate(system: str, name: str, gate_type: str, k: int, new_name: str | None = None) -> dict | None:
    new_name = new_name or name
    with session() as s:
        result = s.run("""
            MATCH (g:Gate {name: $name, system: $system})
            SET g.name = $new_name,
                g.type = $type,
                g.k = $k
            RETURN g.name AS name, g.type AS type, g.k AS k, g.system AS system
        """, name=name, new_name=new_name, system=system, type=gate_type, k=k)
        record = result.single()
        return dict(record) if record else None


def delete_gate(system: str, name: str) -> None:
    with session() as s:
        s.run("""
            MATCH (g:Gate {name: $name, system: $system})
            DETACH DELETE g
        """, name=name, system=system)


def connect_gate_to_gate(system: str, src: str, dst: str, position: int | None = None):
    with session() as s:
        s.run("""
            MATCH (a:Gate {name: $src, system: $system})
            MATCH (b:Gate {name: $dst, system: $system})
            MERGE (a)-[rel:INPUT]->(b)
            ON CREATE SET rel.position = $position
        """, system=system, src=src, dst=dst, position=position)


def connect_gate_to_system(system: str, gate: str):
    with session() as s:
        s.run("""
            MATCH (g:Gate   {name: $gate,   system: $system})
            MATCH (s:System {name: $system})
            MERGE (g)-[:INPUT]->(s)
        """, system=system, gate=gate)


def insert_gate_after(system: str, source: str, new_gate: str) -> None:
    """Insere um gate como próxima etapa em série, sem aninhar o gate anterior nele."""
    with session() as s:
        def work(tx):
            parent_links = list(tx.run("""
                MATCH (src:Gate {name: $source, system: $system})-[rel:INPUT]->(parent)
                WHERE (parent:Gate AND parent.system = $system)
                   OR (parent:System AND parent.name = $system)
                RETURN parent:Gate AS parent_is_gate, parent.type AS parent_type,
                       parent.name AS parent_name, rel.position AS position
            """, system=system, source=source))
            if len(parent_links) != 1:
                raise ValueError("O gate anterior deve ter exatamente uma saída conectada.")
            parent = parent_links[0]

            new_outputs = tx.run("""
                MATCH (new:Gate {name: $new_gate, system: $system})
                OPTIONAL MATCH (new)-[rel:INPUT]->()
                RETURN count(rel) AS n
            """, system=system, new_gate=new_gate).single()
            if not new_outputs or new_outputs["n"]:
                raise ValueError("O novo gate já está conectado a outra saída.")

            if parent["parent_is_gate"] and parent["parent_type"] == "series":
                siblings = list(tx.run("""
                    MATCH (parent:Gate {name: $parent_name, system: $system})
                    MATCH (child)-[rel:INPUT]->(parent)
                    RETURN child.name AS name, elementId(rel) AS rel_id,
                           coalesce(rel.position, 1000000) AS position
                    ORDER BY position, name
                """, system=system, parent_name=parent["parent_name"]))
                source_positions = [index for index, child in enumerate(siblings) if child["name"] == source]
                if len(source_positions) != 1:
                    raise ValueError("O gate anterior não está ligado uma única vez ao gate série.")
                after = source_positions[0] + 1
                updates = [
                    {"rel_id": child["rel_id"], "position": index if index < after else index + 1}
                    for index, child in enumerate(siblings)
                ]
                tx.run("""
                    UNWIND $updates AS item
                    MATCH ()-[rel:INPUT]->()
                    WHERE elementId(rel) = item.rel_id
                    SET rel.position = item.position
                """, updates=updates).consume()
                tx.run("""
                    MATCH (new:Gate {name: $new_gate, system: $system})
                    MATCH (parent:Gate {name: $parent_name, system: $system})
                    CREATE (new)-[:INPUT {position: $position}]->(parent)
                """, system=system, new_gate=new_gate,
                       parent_name=parent["parent_name"], position=after).consume()
                return

            # Uma raiz ou um ramo de um gate paralelo precisa de um gate série
            # agregador para que as duas etapas apareçam como irmãs no canvas.
            existing_names = {
                row["name"] for row in tx.run("""
                    MATCH (g:Gate {system: $system})
                    WHERE g.name STARTS WITH 'SERIE_ETAPAS'
                    RETURN g.name AS name
                """, system=system)
            }
            wrapper_name = "SERIE_ETAPAS"
            suffix = 2
            while wrapper_name in existing_names:
                wrapper_name = f"SERIE_ETAPAS_{suffix:02d}"
                suffix += 1
            tx.run("""
                MATCH (src:Gate {name: $source, system: $system})-[old:INPUT]->(parent)
                WHERE (parent:Gate AND parent.system = $system)
                   OR (parent:System AND parent.name = $system)
                MATCH (new:Gate {name: $new_gate, system: $system})
                CREATE (wrapper:Gate {name: $wrapper_name, system: $system, type: 'series', k: 1, auto_series: true})
                CREATE (src)-[:INPUT {position: 0}]->(wrapper)
                CREATE (new)-[:INPUT {position: 1}]->(wrapper)
                CREATE (wrapper)-[:INPUT {position: coalesce(old.position, 0)}]->(parent)
                DELETE old
            """, system=system, source=source, new_gate=new_gate,
                   wrapper_name=wrapper_name).consume()

        s.execute_write(work)


def wrap_gate_in_parallel(system: str, source: str, parallel_gate: str, series_gate: str) -> None:
    """Troca a saída do gate por um pai paralelo com dois ramos, em uma transação."""
    with session() as s:
        def work(tx):
            source_count = tx.run("""
                MATCH (src:Gate {name: $source, system: $system})
                RETURN count(src) AS n
            """, system=system, source=source).single()["n"]
            if source_count != 1:
                raise ValueError("Gate de origem não encontrado.")

            existing = tx.run("""
                MATCH (g:Gate {system: $system})
                WHERE g.name IN [$parallel_gate, $series_gate]
                RETURN count(g) AS n
            """, system=system, parallel_gate=parallel_gate, series_gate=series_gate).single()["n"]
            if existing:
                raise ValueError("Já existe um gate com um dos nomes escolhidos.")

            outgoing = tx.run("""
                MATCH (src:Gate {name: $source, system: $system})-[rel:INPUT]->(parent)
                WHERE (parent:Gate AND parent.system = $system)
                   OR (parent:System AND parent.name = $system)
                RETURN count(rel) AS n
            """, system=system, source=source).single()["n"]
            if outgoing != 1:
                raise ValueError("O gate deve ter exatamente uma saída conectada para ser colocado em paralelo.")

            tx.run("""
                MATCH (src:Gate {name: $source, system: $system})-[old:INPUT]->(parent)
                WHERE (parent:Gate AND parent.system = $system)
                   OR (parent:System AND parent.name = $system)
                CREATE (parallel:Gate {name: $parallel_gate, system: $system, type: 'parallel', k: 1})
                CREATE (branch:Gate {name: $series_gate, system: $system, type: 'series', k: 1})
                DELETE old
                CREATE (src)-[:INPUT]->(parallel)
                CREATE (branch)-[:INPUT]->(parallel)
                CREATE (parallel)-[:INPUT]->(parent)
            """, system=system, source=source, parallel_gate=parallel_gate, series_gate=series_gate).consume()

        s.execute_write(work)


def place_existing_gates_in_parallel(system: str, source: str, other: str, parallel_gate: str) -> None:
    """Coloca dois gates série existentes sob um novo pai paralelo, sem mover seus inputs."""
    with session() as s:
        def work(tx):
            gate_rows = list(tx.run("""
                MATCH (g:Gate {system: $system})
                WHERE g.name IN [$source, $other, $parallel_gate]
                RETURN g.name AS name, g.type AS type
            """, system=system, source=source, other=other, parallel_gate=parallel_gate))
            gate_types = {row["name"]: row["type"] for row in gate_rows}
            if parallel_gate in gate_types:
                raise ValueError("Já existe um gate com o nome escolhido para o paralelo.")
            if source not in gate_types or other not in gate_types:
                raise ValueError("Um dos gates selecionados não existe no sistema.")
            if gate_types[other] != "series":
                raise ValueError("O segundo ramo deve ser um gate série.")

            links = list(tx.run("""
                MATCH (g:Gate {system: $system})-[rel:INPUT]->(parent)
                WHERE g.name IN [$source, $other]
                  AND ((parent:Gate AND parent.system = $system)
                    OR (parent:System AND parent.name = $system))
                RETURN g.name AS name, elementId(parent) AS parent_id, rel AS rel
            """, system=system, source=source, other=other))
            source_links = [row for row in links if row["name"] == source]
            other_links = [row for row in links if row["name"] == other]
            if len(source_links) != 1 or len(other_links) > 1:
                raise ValueError("Os gates devem ter uma única saída; o segundo gate também pode estar solto.")
            if other_links and other_links[0]["parent_id"] != source_links[0]["parent_id"]:
                raise ValueError("Os gates devem ser irmãos ou o segundo gate deve estar solto.")

            would_cycle = tx.run("""
                MATCH (src:Gate {name: $source, system: $system})
                MATCH (other:Gate {name: $other, system: $system})
                OPTIONAL MATCH path = (src)-[:INPUT*1..]->(other)
                RETURN path IS NOT NULL AS would_cycle
            """, system=system, source=source, other=other).single()["would_cycle"]
            if would_cycle:
                raise ValueError("Esses gates têm uma relação de ancestralidade e não podem ser irmãos.")

            tx.run("""
                MATCH (src:Gate {name: $source, system: $system})-[src_out:INPUT]->(parent)
                WHERE (parent:Gate AND parent.system = $system)
                   OR (parent:System AND parent.name = $system)
                MATCH (other:Gate {name: $other, system: $system})
                OPTIONAL MATCH (other)-[other_out:INPUT]->(parent)
                CREATE (parallel:Gate {name: $parallel_gate, system: $system, type: 'parallel', k: 1})
                DELETE src_out
                FOREACH (rel IN CASE WHEN other_out IS NULL THEN [] ELSE [other_out] END | DELETE rel)
                CREATE (src)-[:INPUT]->(parallel)
                CREATE (other)-[:INPUT]->(parallel)
                CREATE (parallel)-[:INPUT]->(parent)
            """, system=system, source=source, other=other, parallel_gate=parallel_gate).consume()

        s.execute_write(work)


def system_reference_would_cycle(parent_system: str, child_system: str) -> bool:
    if parent_system == child_system:
        return True
    with session() as s:
        result = s.run("""
            MATCH (parent:System {name: $parent_system})
            MATCH (child:System {name: $child_system})
            OPTIONAL MATCH path = (parent)-[:INPUT*1..]->(child)
            RETURN path IS NOT NULL AS would_cycle
        """, parent_system=parent_system, child_system=child_system)
        record = result.single()
        return bool(record and record["would_cycle"])


def connect_system_to_gate(parent_system: str, child_system: str, gate: str):
    with session() as s:
        s.run("""
            MATCH (child:System {name: $child_system})
            WHERE coalesce(child.active, true) = true
            MATCH (g:Gate {name: $gate, system: $parent_system})
            MERGE (child)-[:INPUT]->(g)
        """, parent_system=parent_system, child_system=child_system, gate=gate)


# ─────────────────────────────────────────────────────────────────────────────
# LOAD GRAPH — retorna estrutura pura para o engine
# ─────────────────────────────────────────────────────────────────────────────

def _infer_block_fields(data: dict, failure_modes: list | None = None) -> None:
    """Completa a semântica de blocos legados sem sobrescrever campos explícitos."""
    repairable = bool(data.get("repairable"))
    repair_times = list(data.get("repair_times") or [])
    model_type = infer_block_model_type(
        model_type=data.get("model_type"), repairable=repairable,
        repair_times=repair_times, failure_modes=failure_modes,
    )
    data["model_type"] = model_type
    data["failure_process"] = data.get("failure_process") or infer_failure_process(
        model_type=model_type, failure_modes=failure_modes,
    )
    data["repair_process"] = data.get("repair_process") or infer_repair_process(
        model_type=model_type, repairable=repairable, repair_times=repair_times,
    )


def _prefixed_name(prefix: str, name: str) -> str:
    return f"{prefix}/{name}" if prefix else name


def _load_single(s, system_name: str) -> dict:
    versions.capture_system(s, system_name)
    # Layout v4 owns its wiring. Read the component data from this system only.
    canvas = get_canvas(system_name)
    if canvas.get("version") == 4:
        from rbd.direct_canvas import compile_canvas
        blocks = list_blocks(system_name)
        modes = {}
        for row in s.run("""
            MATCH (fm:FailureMode {system: $system})
            RETURN fm.block AS block, fm.name AS name, fm.ttf AS ttf,
                   fm.suspended AS suspended, fm.prior_params AS prior,
                   fm.selected_distribution AS selected_distribution
            ORDER BY fm.name
        """, system=system_name):
            modes.setdefault(row["block"], []).append({
                "name": row["name"], "ttf": row["ttf"] or [],
                "suspended": row["suspended"] or [],
                "prior_params": json.loads(row["prior"]) if row["prior"] else None,
                "selected_distribution": row.get("selected_distribution"),
            })
        for block in blocks:
            block["failure_modes"] = modes.get(block["name"], [])
            for key in ("ttf", "suspended", "repair_times"):
                block[key] = block.get(key) or []
        visible = {n.get("id") for n in canvas["nodes"] if isinstance(n.get("id"), str)}
        # Hierarchical series groups are implicit in the direct wiring.
        gates = [g for g in list_gates(system_name)
                 if g["type"] != "series" or "gate:" + g["name"] in visible]
        return compile_canvas(canvas, blocks, gates)

    # Gate raiz = gate com INPUT direto para o System
    root_result = s.run("""
        MATCH (g:Gate {system: $system})-[:INPUT]->(:System {name: $system})
        RETURN g.name AS name, g.type AS type, g.k AS k
    """, system=system_name)
    root_rows = list(root_result)

    if not root_rows:
        raise ValueError(f"Nenhum gate conectado ao sistema '{system_name}'.")
    if len(root_rows) > 1:
        names = [r["name"] for r in root_rows]
        raise ValueError(f"Múltiplos gates conectados ao sistema: {names}. Apenas um é permitido.")

    root_row = root_rows[0]

    # Todos os gates do sistema e seus filhos diretos
    children_result = s.run("""
        MATCH (g:Gate {system: $system})
        OPTIONAL MATCH (child)-[input:INPUT]->(g)
        RETURN
            g.name  AS gate_name,
            g.type  AS gate_type,
            g.k     AS gate_k,
            coalesce(g.auto_series, false) AS gate_auto_series,
            CASE
                WHEN child:Block THEN 'block'
                WHEN child:Gate  THEN 'gate'
                WHEN child:System THEN 'system'
                ELSE null
            END AS child_kind,
            CASE WHEN child IS NOT NULL THEN child.name ELSE null END AS child_name,
            CASE WHEN child:Block THEN child.model_type                 ELSE null END AS child_model_type,
            CASE WHEN child:Block THEN child.failure_process            ELSE null END AS child_failure_process,
            CASE WHEN child:Block THEN child.repair_process             ELSE null END AS child_repair_process,
            coalesce(child.crow_scenario, 'operational') AS child_crow_scenario,
            CASE WHEN child:Block THEN child.observation_end ELSE null END AS child_observation_end,
            CASE WHEN child:Block THEN child.ttf                        ELSE null END AS child_ttf,
            CASE WHEN child:Block THEN coalesce(child.suspended, [])    ELSE null END AS child_suspended,
            CASE WHEN child:Block THEN child.repairable                 ELSE null END AS child_repairable,
            CASE WHEN child:Block THEN child.repair_times               ELSE null END AS child_repair_times,
            CASE WHEN child:Block THEN coalesce(child.repair_policy, 'perfect_repair') ELSE null END AS child_repair_policy,
            CASE WHEN child:Block THEN coalesce(child.repair_effectiveness_q, 0.0) ELSE null END AS child_repair_effectiveness_q,
            CASE WHEN child:Block THEN coalesce(child.feasibility, 0.5) ELSE null END AS child_feasibility,
            CASE WHEN child:Block THEN coalesce(child.r_max, 1.0)       ELSE null END AS child_r_max,
            CASE WHEN child:Block THEN child.custo_pmm                  ELSE null END AS child_custo_pmm,
            CASE WHEN child:Block THEN child.corrective_cost            ELSE null END AS child_corrective_cost,
            CASE WHEN child:Block THEN child.codigo_bom                 ELSE null END AS child_codigo_bom,
            CASE WHEN child:Block THEN child.selected_distribution ELSE null END AS child_selected_distribution
        ORDER BY gate_name, coalesce(input.position, 1000000), child_name
    """, system=system_name)

    gates: dict[str, dict] = {}
    for row in children_result:
        gname = row["gate_name"]
        if gname not in gates:
            gates[gname] = {
                "name": gname,
                "type": row["gate_type"],
                "k":    row["gate_k"] or 1,
                "auto_series": bool(row["gate_auto_series"]),
                "children": [],
            }
        if row["child_kind"] == "block":
            # Busca modos de falha deste bloco
            fm_result = s.run("""
                MATCH (fm:FailureMode {block: $block, system: $system})
                RETURN fm.name      AS name,
                       fm.ttf       AS ttf,
                       coalesce(fm.suspended, []) AS suspended,
                       fm.prior_params AS prior_params_json,
                       fm.selected_distribution AS selected_distribution
                ORDER BY fm.name
            """, block=row["child_name"], system=system_name)
            failure_modes = [
                {
                    "name":         r["name"],
                    "ttf":          list(r["ttf"] or []),
                    "suspended":    list(r["suspended"] or []),
                    "prior_params": json.loads(r["prior_params_json"])
                                    if r.get("prior_params_json") else None,
                    "selected_distribution": r.get("selected_distribution"),
                }
                for r in fm_result
            ]
            block_fields = {
                "model_type": row.get("child_model_type"),
                "failure_process": row.get("child_failure_process"),
                "repair_process": row.get("child_repair_process"),
                "repairable": bool(row.get("child_repairable")),
                "repair_times": list(row.get("child_repair_times") or []),
            }
            _infer_block_fields(block_fields, failure_modes=failure_modes)
            gates[gname]["children"].append({
                "kind": "block",
                "name": row["child_name"],
                "model_type": block_fields["model_type"],
                "failure_process": block_fields["failure_process"],
                "repair_process": block_fields["repair_process"],
                "ttf":           list(row["child_ttf"] or []),
                "crow_scenario": row.get("child_crow_scenario", "operational"),
                "observation_end": row.get("child_observation_end"),
                "suspended":     list(row.get("child_suspended") or []),
                "repairable":    row.get("child_repairable") or False,
                "repair_times":  list(row.get("child_repair_times") or []),
                "repair_policy": row.get("child_repair_policy") or "perfect_repair",
                "repair_effectiveness_q": float(row.get("child_repair_effectiveness_q") or 0.0),
                "feasibility":   float(row.get("child_feasibility") or 0.5),
                "r_max":         float(row.get("child_r_max") or 1.0),
                "custo_pmm":     row.get("child_custo_pmm"),
                "corrective_cost": row.get("child_corrective_cost"),
                "codigo_bom":    row.get("child_codigo_bom"),
                "selected_distribution": row.get("child_selected_distribution"),
                "failure_modes": failure_modes,
            })
        elif row["child_kind"] == "gate":
            gates[gname]["children"].append({
                "kind": "gate",
                "name": row["child_name"],
            })
        elif row["child_kind"] == "system":
            gates[gname]["children"].append({
                "kind": "system",
                "name": row["child_name"],
            })

    return {
        "root_gate": {"name": root_row["name"], "type": root_row["type"], "k": root_row["k"] or 1},
        "gates": gates,
    }

def _expand_systems(s, raw: dict, stack: list[str], prefix: str = "") -> dict:
    expanded_gates: dict[str, dict] = {}
    root_name = _prefixed_name(prefix, raw["root_gate"]["name"])

    for gate_name, gate in raw["gates"].items():
        expanded_name = _prefixed_name(prefix, gate_name)
        expanded_gate = {
            "name": expanded_name,
            "type": gate["type"],
            "k": gate.get("k") or 1,
            "children": [],
        }
        for child in gate.get("children", []):
            if child.get("kind") == "gate":
                expanded_gate["children"].append({
                    "kind": "gate",
                    "name": _prefixed_name(prefix, child["name"]),
                })
            elif child.get("kind") == "block":
                expanded_child = dict(child)
                expanded_child["name"] = _prefixed_name(prefix, child["name"])
                expanded_gate["children"].append(expanded_child)
            elif child.get("kind") == "system":
                child_system = child["name"]
                if child_system in stack:
                    chain = " -> ".join(stack + [child_system])
                    raise ValueError(f"Referência circular entre sistemas: {chain}.")
                ownership = s.run("""
                    MATCH (parent:System {name: $parent}), (child:System {name: $child})
                    WHERE coalesce(child.active, true) = true
                      AND (parent.owner IS NULL OR child.owner = parent.owner)
                    RETURN count(child) AS n
                """, parent=stack[-1], child=child_system)
                if ownership.single()["n"] == 0:
                    raise ValueError(f"Sistema filho '{child_system}' não pertence ao proprietário do sistema.")
                child_raw = _load_single(s, child_system)
                child_prefix = _prefixed_name(prefix, child_system)
                child_expanded = _expand_systems(
                    s,
                    child_raw,
                    stack + [child_system],
                    child_prefix,
                )
                expanded_gates.update(child_expanded["gates"])
                expanded_gate["children"].append({
                    "kind": "gate",
                    "name": child_expanded["root_gate"]["name"],
                })
        expanded_gates[expanded_name] = expanded_gate

    return {
        "root_gate": {
            "name": root_name,
            "type": raw["root_gate"]["type"],
            "k": raw["root_gate"].get("k") or 1,
        },
        "gates": expanded_gates,
    }


def load_graph(system: str, expand_systems: bool = True) -> dict:
    """
    Retorna o grafo do sistema como dict pronto para engine.build_tree().

    Formato:
    {
        "root_gate": {"name": str, "type": str, "k": int},
        "gates": {
            gate_name: {
                "name": str, "type": str, "k": int,
                "children": [
                    {"kind": "block", "name": str, "ttf": [...]} |
                    {"kind": "gate",  "name": str}
                ]
            }
        }
    }
    """
    with session() as s:
        raw = _load_single(s, system)
        if not expand_systems:
            return raw
        return _expand_systems(s, raw, [system])


# ─────────────────────────────────────────────────────────────────────────────
# PRIOR BAYESIANO — persistência no nó :FailureMode
# ─────────────────────────────────────────────────────────────────────────────

def save_prior(system: str, block: str, mode: str, prior_params: dict):
    """Persiste os parâmetros do prior após cada ajuste Bayesiano."""
    with session() as s:
        s.run("""
            MATCH (fm:FailureMode {name: $mode, block: $block, system: $system})
            SET fm.prior_dist   = $dist_type,
                fm.prior_params = $params_json,
                fm.prior_n      = $n
        """, mode=mode, block=block, system=system,
             dist_type=prior_params.get("dist_type", ""),
             params_json=json.dumps(prior_params),
             n=prior_params.get("n", 0))


def load_prior(system: str, block: str, mode: str) -> dict | None:
    """Carrega prior salvo. Retorna None se não existir."""
    with session() as s:
        result = s.run("""
            MATCH (fm:FailureMode {name: $mode, block: $block, system: $system})
            RETURN fm.prior_params AS params_json
        """, mode=mode, block=block, system=system)
        rows = list(result)
        if not rows or not rows[0]["params_json"]:
            return None
        try:
            return json.loads(rows[0]["params_json"])
        except Exception:
            return None
