"""
db.py — Queries Cypher. Sem lógica de negócio.
"""
from __future__ import annotations

import json
from contextlib import contextmanager

from neo4j import GraphDatabase, Driver

from rbd.models import infer_block_model_type, infer_failure_process, infer_repair_process
from rbd.snapshots import normalize_snapshot, require_snapshot


_driver: Driver | None = None


def init(uri: str, user: str, password: str):
    global _driver
    _driver = GraphDatabase.driver(uri, auth=(user, password))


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

def create_system(name: str):
    with session() as s:
        s.run("""
            MATCH (stale:System {name: $name})
            WHERE coalesce(stale.active, false) = false
            WITH collect(stale) AS stale_systems,
                 datetime() AS archived_at,
                 timestamp() AS archived_ts
            FOREACH (stale IN stale_systems |
                SET stale.original_name = coalesce(stale.original_name, stale.name),
                    stale.name          = $name + '__archived__' + toString(archived_ts) + '__' + toString(id(stale)),
                    stale.active        = false,
                    stale.archived_at   = archived_at
            )
            CREATE (:System {
                name:       $name,
                active:     true,
                created_at: datetime()
            })
        """, name=name)


def list_systems() -> list[str]:
    with session() as s:
        result = s.run("""
            MATCH (s:System)
            WHERE coalesce(s.active, true) = true
            RETURN s.name AS name
            ORDER BY s.name
        """)
        return [r["name"] for r in result]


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
                 model_type: str | None = None):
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
                repair_policy: $repair_policy,
                repair_effectiveness_q: $repair_effectiveness_q,
                feasibility:  $feasibility,
                r_max:        $r_max,
                custo_pmm:    $custo_pmm,
                codigo_bom:   $codigo_bom
            })
        """, name=name, system=system, model_type=model_type, ttf=ttf,
             failure_process=failure_process, repair_process=repair_process,
             suspended=suspended or [],
             repairable=repairable, repair_times=repair_times,
             repair_policy=repair_policy, repair_effectiveness_q=repair_effectiveness_q,
             feasibility=feasibility, r_max=r_max,
             custo_pmm=custo_pmm, codigo_bom=codigo_bom)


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


def append_block_ttf(system: str, name: str, new_ttf: list[float]) -> dict:
    """Acrescenta novos TTFs ao histórico direto de um bloco."""
    with session() as s:
        result = s.run("""
            MATCH (b:Block {name: $name, system: $system})
            SET b.ttf = coalesce(b.ttf, []) + $new_ttf
            RETURN b.name AS name, b.ttf AS ttf,
                   b.model_type AS model_type,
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
                   b.codigo_bom AS codigo_bom,
                   b.system AS system
        """, name=name, system=system, new_ttf=new_ttf)
        record = result.single()
        if not record:
            return {}
        data = dict(record)
        data["model_type"] = infer_block_model_type(
            model_type=data.get("model_type"),
            repairable=bool(data.get("repairable")),
            repair_times=list(data.get("repair_times") or []),
        )
        data["failure_process"] = data.get("failure_process") or infer_failure_process(
            model_type=data["model_type"],
        )
        data["repair_process"] = data.get("repair_process") or infer_repair_process(
            model_type=data["model_type"],
            repairable=bool(data.get("repairable")),
            repair_times=list(data.get("repair_times") or []),
        )
        return data


def list_blocks(system: str) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (b:Block {system: $system})
            OPTIONAL MATCH (fm:FailureMode {block: b.name, system: $system})
            RETURN b.name AS name, b.ttf AS ttf,
                   b.model_type AS model_type,
                   b.failure_process AS failure_process,
                   b.repair_process AS repair_process,
                   coalesce(b.suspended, []) AS suspended,
                   b.repairable AS repairable,
                   b.repair_times AS repair_times, b.feasibility AS feasibility,
                   coalesce(b.repair_policy, 'perfect_repair') AS repair_policy,
                   coalesce(b.repair_effectiveness_q, 0.0) AS repair_effectiveness_q,
                   b.r_max AS r_max,
                   b.custo_pmm AS custo_pmm,
                   b.codigo_bom AS codigo_bom,
                   b.system AS system,
                   count(fm) AS failure_mode_count
            ORDER BY b.name
        """, system=system)
        rows = []
        for r in result:
            data = dict(r)
            failure_mode_count = int(data.pop("failure_mode_count") or 0)
            data["model_type"] = infer_block_model_type(
                model_type=data.get("model_type"),
                repairable=bool(data.get("repairable")),
                repair_times=list(data.get("repair_times") or []),
                failure_modes=[None] * failure_mode_count,
            )
            data["failure_process"] = data.get("failure_process") or infer_failure_process(
                model_type=data["model_type"],
                failure_modes=[None] * failure_mode_count,
            )
            data["repair_process"] = data.get("repair_process") or infer_repair_process(
                model_type=data["model_type"],
                repairable=bool(data.get("repairable")),
                repair_times=list(data.get("repair_times") or []),
            )
            rows.append(data)
        return rows


def block_exists(system: str, name: str) -> bool:
    with session() as s:
        result = s.run("""
            MATCH (b:Block {name: $name, system: $system})
            RETURN count(b) AS n
        """, name=name, system=system)
        return result.single()["n"] > 0


def connect_block_to_gate(system: str, block: str, gate: str):
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $block, system: $system})
            MATCH (g:Gate  {name: $gate,  system: $system})
            MERGE (b)-[:INPUT]->(g)
        """, system=system, block=block, gate=gate)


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
                   fm.system    AS system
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


def delete_failure_mode(system: str, block: str, name: str):
    with session() as s:
        s.run("""
            MATCH (fm:FailureMode {name: $name, block: $block, system: $system})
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

def save_snapshots(system: str, block_results: list[dict]):
    with session() as s:
        for raw in block_results:
            b = require_snapshot(raw)

            s.run("""
                MATCH (blk:Block {name: $block, system: $system})
                CREATE (blk)-[:HAS_SNAPSHOT]->(:Snapshot {
                    timestamp:              datetime(),
                    t:                      $t,
                    bx:                     $bx,
                    R_t:                    $R_t,
                    F_t:                    $F_t,
                    mttf:                   $mttf,
                    bx_life:                $bx_life,
                    hazard_t:               $hazard_t,
                    birnbaum_importance:    $birnbaum_importance,
                    criticality_importance: $criticality_importance,
                    R_equipamento:          $R_equipamento,
                    R_sistema:              $R_sistema,
                    dist:                   $dist,
                    ad_warn:                $ad_warn
                })
            """,
            system=system, block=b["block"],
            t=b["t_analise"], bx=b.get("bx"),
            R_t=b["R_componente"], F_t=b["F_t"],
            mttf=b.get("mttf"), bx_life=b.get("bx_life"),
            hazard_t=b.get("hazard_t") or 0.0,
            birnbaum_importance=b.get("birnbaum_importance"),
            criticality_importance=b.get("criticality_importance"),
            R_equipamento=b.get("R_equipamento"),
            R_sistema=b.get("R_sistema"),
            dist=b.get("dist"), ad_warn=b.get("ad_warn", False),
            )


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


def connect_gate_to_gate(system: str, src: str, dst: str):
    with session() as s:
        s.run("""
            MATCH (a:Gate {name: $src, system: $system})
            MATCH (b:Gate {name: $dst, system: $system})
            MERGE (a)-[:INPUT]->(b)
        """, system=system, src=src, dst=dst)


def connect_gate_to_system(system: str, gate: str):
    with session() as s:
        s.run("""
            MATCH (g:Gate   {name: $gate,   system: $system})
            MATCH (s:System {name: $system})
            MERGE (g)-[:INPUT]->(s)
        """, system=system, gate=gate)


# ─────────────────────────────────────────────────────────────────────────────
# LOAD GRAPH — retorna estrutura pura para o engine
# ─────────────────────────────────────────────────────────────────────────────

def load_graph(system: str) -> dict:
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
        # Gate raiz = gate com INPUT direto para o System
        root_result = s.run("""
            MATCH (g:Gate {system: $system})-[:INPUT]->(:System {name: $system})
            RETURN g.name AS name, g.type AS type, g.k AS k
        """, system=system)
        root_rows = list(root_result)

        if not root_rows:
            raise ValueError(f"Nenhum gate conectado ao sistema '{system}'.")
        if len(root_rows) > 1:
            names = [r["name"] for r in root_rows]
            raise ValueError(f"Múltiplos gates conectados ao sistema: {names}. Apenas um é permitido.")

        root_row = root_rows[0]

        # Todos os gates do sistema e seus filhos diretos
        children_result = s.run("""
            MATCH (g:Gate {system: $system})
            OPTIONAL MATCH (child)-[:INPUT]->(g)
            RETURN
                g.name  AS gate_name,
                g.type  AS gate_type,
                g.k     AS gate_k,
                CASE
                    WHEN child:Block THEN 'block'
                    WHEN child:Gate  THEN 'gate'
                    ELSE null
                END AS child_kind,
                CASE WHEN child IS NOT NULL THEN child.name ELSE null END AS child_name,
                CASE WHEN child:Block THEN child.model_type                 ELSE null END AS child_model_type,
                CASE WHEN child:Block THEN child.failure_process            ELSE null END AS child_failure_process,
                CASE WHEN child:Block THEN child.repair_process             ELSE null END AS child_repair_process,
                CASE WHEN child:Block THEN child.ttf                        ELSE null END AS child_ttf,
                CASE WHEN child:Block THEN coalesce(child.suspended, [])    ELSE null END AS child_suspended,
                CASE WHEN child:Block THEN child.repairable                 ELSE null END AS child_repairable,
                CASE WHEN child:Block THEN child.repair_times               ELSE null END AS child_repair_times,
                CASE WHEN child:Block THEN coalesce(child.repair_policy, 'perfect_repair') ELSE null END AS child_repair_policy,
                CASE WHEN child:Block THEN coalesce(child.repair_effectiveness_q, 0.0) ELSE null END AS child_repair_effectiveness_q,
                CASE WHEN child:Block THEN coalesce(child.feasibility, 0.5) ELSE null END AS child_feasibility,
                CASE WHEN child:Block THEN coalesce(child.r_max, 1.0)       ELSE null END AS child_r_max,
                CASE WHEN child:Block THEN child.custo_pmm                  ELSE null END AS child_custo_pmm,
                CASE WHEN child:Block THEN child.codigo_bom                 ELSE null END AS child_codigo_bom
            ORDER BY gate_name, child_name
        """, system=system)

        gates: dict[str, dict] = {}
        for row in children_result:
            gname = row["gate_name"]
            if gname not in gates:
                gates[gname] = {
                    "name": gname,
                    "type": row["gate_type"],
                    "k":    row["gate_k"] or 1,
                    "children": [],
                }
            if row["child_kind"] == "block":
                # Busca modos de falha deste bloco
                fm_result = s.run("""
                    MATCH (fm:FailureMode {block: $block, system: $system})
                    RETURN fm.name      AS name,
                           fm.ttf       AS ttf,
                           coalesce(fm.suspended, []) AS suspended,
                           fm.prior_params AS prior_params_json
                    ORDER BY fm.name
                """, block=row["child_name"], system=system)
                failure_modes = [
                    {
                        "name":         r["name"],
                        "ttf":          list(r["ttf"] or []),
                        "suspended":    list(r["suspended"] or []),
                        "prior_params": __import__("json").loads(r["prior_params_json"])
                                        if r.get("prior_params_json") else None,
                    }
                    for r in fm_result
                ]
                gates[gname]["children"].append({
                    "kind":          "block",
                    "name":          row["child_name"],
                    "model_type":    infer_block_model_type(
                        model_type=row.get("child_model_type"),
                        repairable=bool(row.get("child_repairable")),
                        repair_times=list(row.get("child_repair_times") or []),
                        failure_modes=failure_modes,
                    ),
                    "failure_process": row.get("child_failure_process") or infer_failure_process(
                        model_type=infer_block_model_type(
                            model_type=row.get("child_model_type"),
                            repairable=bool(row.get("child_repairable")),
                            repair_times=list(row.get("child_repair_times") or []),
                            failure_modes=failure_modes,
                        ),
                        failure_modes=failure_modes,
                    ),
                    "repair_process": row.get("child_repair_process") or infer_repair_process(
                        model_type=infer_block_model_type(
                            model_type=row.get("child_model_type"),
                            repairable=bool(row.get("child_repairable")),
                            repair_times=list(row.get("child_repair_times") or []),
                            failure_modes=failure_modes,
                        ),
                        repairable=bool(row.get("child_repairable")),
                        repair_times=list(row.get("child_repair_times") or []),
                    ),
                    "ttf":           list(row["child_ttf"] or []),
                    "suspended":     list(row.get("child_suspended") or []),
                    "repairable":    row.get("child_repairable") or False,
                    "repair_times":  list(row.get("child_repair_times") or []),
                    "repair_policy": row.get("child_repair_policy") or "perfect_repair",
                    "repair_effectiveness_q": float(row.get("child_repair_effectiveness_q") or 0.0),
                    "feasibility":   float(row.get("child_feasibility") or 0.5),
                    "r_max":         float(row.get("child_r_max") or 1.0),
                    "custo_pmm":     row.get("child_custo_pmm"),
                    "codigo_bom":    row.get("child_codigo_bom"),
                    "failure_modes": failure_modes,
                })
            elif row["child_kind"] == "gate":
                gates[gname]["children"].append({
                    "kind": "gate",
                    "name": row["child_name"],
                })

        return {
            "root_gate": {"name": root_row["name"], "type": root_row["type"], "k": root_row["k"] or 1},
            "gates": gates,
        }


# ─────────────────────────────────────────────────────────────────────────────
# PRIOR BAYESIANO — persistência no nó :FailureMode
# ─────────────────────────────────────────────────────────────────────────────

def save_prior(system: str, block: str, mode: str, prior_params: dict):
    """Persiste os parâmetros do prior após cada ajuste Bayesiano."""
    import json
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
    import json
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
