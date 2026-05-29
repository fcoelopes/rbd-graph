"""
db.py — Queries Cypher. Sem lógica de negócio.
"""
from __future__ import annotations

from contextlib import contextmanager

from neo4j import GraphDatabase, Driver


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
        s.run("CREATE (:System {name: $name})", name=name)


def list_systems() -> list[str]:
    with session() as s:
        result = s.run("MATCH (s:System) RETURN s.name AS name ORDER BY s.name")
        return [r["name"] for r in result]


def system_exists(name: str) -> bool:
    with session() as s:
        result = s.run("MATCH (s:System {name: $name}) RETURN count(s) AS n", name=name)
        return result.single()["n"] > 0


def delete_system(name: str):
    with session() as s:
        s.run("""
            MATCH (s:System {name: $name})
            OPTIONAL MATCH (b:Block {system: $name})
            OPTIONAL MATCH (g:Gate  {system: $name})
            DETACH DELETE s, b, g
        """, name=name)


# ─────────────────────────────────────────────────────────────────────────────
# BLOCKS
# ─────────────────────────────────────────────────────────────────────────────

def create_block(system: str, name: str, ttf: list[float],
                 repairable: bool = False, repair_times: list[float] | None = None,
                 feasibility: float = 0.5, r_max: float = 1.0):
    with session() as s:
        s.run("""
            CREATE (:Block {
                name:         $name,
                system:       $system,
                ttf:          $ttf,
                repairable:   $repairable,
                repair_times: $repair_times,
                feasibility:  $feasibility,
                r_max:        $r_max
            })
        """, name=name, system=system, ttf=ttf,
             repairable=repairable, repair_times=repair_times or [],
             feasibility=feasibility, r_max=r_max)


def list_blocks(system: str) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (b:Block {system: $system})
            RETURN b.name AS name, b.ttf AS ttf, b.repairable AS repairable,
                   b.repair_times AS repair_times, b.feasibility AS feasibility,
                   b.r_max AS r_max, b.system AS system
            ORDER BY b.name
        """, system=system)
        return [dict(r) for r in result]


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

def create_failure_mode(system: str, block: str, name: str, ttf: list[float]):
    with session() as s:
        s.run("""
            MATCH (b:Block {name: $block, system: $system})
            CREATE (fm:FailureMode {name: $name, block: $block, system: $system, ttf: $ttf})
            CREATE (fm)-[:MODE_OF]->(b)
        """, system=system, block=block, name=name, ttf=ttf)


def list_failure_modes(system: str, block: str) -> list[dict]:
    with session() as s:
        result = s.run("""
            MATCH (fm:FailureMode {block: $block, system: $system})
            RETURN fm.name AS name, fm.ttf AS ttf,
                   fm.block AS block, fm.system AS system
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
        for b in block_results:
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
            system=system, block=b["name"],
            t=b["t"], bx=b["bx"],
            R_t=b["R_t"], F_t=1.0 - b["R_t"],
            mttf=b["mttf"], bx_life=b["bx_life"],
            hazard_t=b["hazard_t"] or 0.0,
            birnbaum_importance=b["birnbaum_importance"],
            criticality_importance=b["criticality_importance"],
            R_equipamento=b["R_equipamento"],
            R_sistema=b["R_sistema"],
            dist=b["dist"], ad_warn=b["ad_warn"],
            )


def list_snapshots(system: str, block: str) -> list[dict]:
    """Lista snapshots de um bloco ordenados por timestamp."""
    with session() as s:
        result = s.run("""
            MATCH (:Block {name: $block, system: $system})-[:HAS_SNAPSHOT]->(sn:Snapshot)
            RETURN
                toString(sn.timestamp)      AS timestamp,
                sn.t                        AS t,
                sn.bx                       AS bx,
                sn.R_t                      AS R_t,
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
        return [dict(r) for r in result]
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
                CASE WHEN child:Block THEN child.ttf          ELSE null END AS child_ttf,
                CASE WHEN child:Block THEN child.repairable   ELSE null END AS child_repairable,
                CASE WHEN child:Block THEN child.repair_times ELSE null END AS child_repair_times,
                CASE WHEN child:Block THEN coalesce(child.feasibility, 0.5) ELSE null END AS child_feasibility,
                CASE WHEN child:Block THEN coalesce(child.r_max, 1.0)       ELSE null END AS child_r_max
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
                    RETURN fm.name AS name, fm.ttf AS ttf
                    ORDER BY fm.name
                """, block=row["child_name"], system=system)
                failure_modes = [
                    {"name": r["name"], "ttf": list(r["ttf"] or [])}
                    for r in fm_result
                ]
                gates[gname]["children"].append({
                    "kind":          "block",
                    "name":          row["child_name"],
                    "ttf":           list(row["child_ttf"] or []),
                    "repairable":    row.get("child_repairable") or False,
                    "repair_times":  list(row.get("child_repair_times") or []),
                    "feasibility":   float(row.get("child_feasibility") or 0.5),
                    "r_max":         float(row.get("child_r_max") or 1.0),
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
