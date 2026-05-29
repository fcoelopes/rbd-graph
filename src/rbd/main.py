"""
main.py — FastAPI app
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from rbd import db, engine
from rbd.models import (
    BlockConnectRequest, BlockCreate, BlockResponse,
    CriteriaResponse, ComponentCriteria,
    FailureModeCreate, FailureModeAppend, FailureModeResponse,
    GateConnectRequest, GateCreate, GateResponse,
    SystemCreate, SystemResponse,
    CalcResponse,
)

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init(
        uri=os.environ["NEO4J_URI"],
        user=os.environ["NEO4J_USER"],
        password=os.environ["NEO4J_PASSWORD"],
    )
    db.setup_constraints()
    yield
    db.close()


app = FastAPI(title="RBD Graph Calculator", version="0.1.0", lifespan=lifespan)


# ─────────────────────────────────────────────────────────────────────────────
# SYSTEMS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/systems", response_model=SystemResponse, status_code=201)
def create_system(body: SystemCreate):
    if db.system_exists(body.name):
        raise HTTPException(409, f"Sistema '{body.name}' já existe.")
    db.create_system(body.name)
    return SystemResponse(name=body.name)


@app.get("/systems", response_model=list[SystemResponse])
def list_systems():
    return [SystemResponse(name=n) for n in db.list_systems()]


@app.delete("/systems/{name}", status_code=204)
def delete_system(name: str):
    if not db.system_exists(name):
        raise HTTPException(404, f"Sistema '{name}' não existe.")
    db.delete_system(name)


# ─────────────────────────────────────────────────────────────────────────────
# BLOCKS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/systems/{system}/blocks", response_model=BlockResponse, status_code=201)
def create_block(system: str, body: BlockCreate):
    _require_system(system)
    if db.block_exists(system, body.name):
        raise HTTPException(409, f"Bloco '{body.name}' já existe no sistema '{system}'.")
    db.create_block(system, body.name, body.ttf, body.repairable, body.repair_times, body.feasibility, body.r_max)
    return BlockResponse(
        name=body.name, ttf=body.ttf,
        repairable=body.repairable, repair_times=body.repair_times,
        feasibility=body.feasibility, r_max=body.r_max, system=system,
    )


@app.get("/systems/{system}/criteria", response_model=CriteriaResponse)
def criteria(
    system: str,
    t:   float = Query(..., gt=0,         description="Instante t para avaliação"),
    bx:  float = Query(10.0, gt=0, lt=100, description="Percentil Bx"),
):
    """
    Exporta critérios por componente prontos para o PROMETHEE II.
    Payload enxuto: R(t), F(t), MTTF, Bx Life, λ(t), IB, CI.
    """
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))

    try:
        result = engine.calc(system, raw, t, bx=bx)
    except RuntimeError as e:
        raise HTTPException(500, str(e))

    components = []

    # Componentes não reparáveis
    for b in result.blocks_nr:
        m = b.metrics
        components.append(ComponentCriteria(
            component=b.name,
            system=system,
            t=t,
            R_t=b.R_t,
            F_t=1.0 - b.R_t,
            mttf=m.mttf,
            bx_life=m.bx_life,
            bx=m.bx,
            hazard_t=m.hazard_t,
            birnbaum_importance=m.birnbaum_importance,
            criticality_importance=m.criticality_importance,
        ))

    # Componentes reparáveis
    for b in result.blocks_r:
        m = b.metrics
        components.append(ComponentCriteria(
            component=b.name,
            system=system,
            t=t,
            R_t=m.availability,        # usa A como proxy de R para PROMETHEE
            F_t=1.0 - m.availability,
            mttf=m.mttf_at_t,
            bx_life=0.0,               # não aplicável para reparáveis
            bx=bx,
            hazard_t=m.intensity_at_t,
            birnbaum_importance=m.birnbaum_importance,
            criticality_importance=m.criticality_importance,
            availability=m.availability,
            mttr=m.mttr,
        ))

    # Ordena por CI decrescente — ranking natural para PROMETHEE
    components.sort(key=lambda c: c.criticality_importance, reverse=True)

    return CriteriaResponse(
        system=system,
        t=t,
        bx=bx,
        R_sistema=result.R,
        A_sistema=result.availability,
        components=components,
    )


@app.get("/systems/{system}/optimize")
def optimize(
    system: str,
    t:        float = Query(..., gt=0,          description="Instante t para a análise"),
    r_target: float = Query(..., gt=0, lt=1.0,  description="Meta de confiabilidade do sistema (ex: 0.95)"),
):
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        return engine.optimize_allocation(system, raw, t, r_target)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.get("/systems/{system}/importance-curve")
def importance_curve(
    system:   str,
    n_points: int = Query(50, ge=10, le=200, description="Número de pontos na curva"),
):
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        return engine.importance_curve(system, raw, n_points)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.get("/systems/{system}/blocks/{block}/history")
def block_history(system: str, block: str):
    """Lista snapshots históricos de um bloco ordenados por timestamp."""
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    return db.list_snapshots(system, block)
    _require_system(system)
    return [BlockResponse(**b) for b in db.list_blocks(system)]


@app.post("/systems/{system}/blocks/{block}/connect", status_code=204)
def connect_block(system: str, block: str, body: BlockConnectRequest):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe no sistema '{system}'.")
    if not db.gate_exists(system, body.gate):
        raise HTTPException(404, f"Gate '{body.gate}' não existe no sistema '{system}'.")
    db.connect_block_to_gate(system, block, body.gate)


# ─────────────────────────────────────────────────────────────────────────────
# FAILURE MODES
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/systems/{system}/blocks/{block}/modes", status_code=201)
def add_failure_mode(system: str, block: str, body: FailureModeCreate):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    if db.failure_mode_exists(system, block, body.name):
        raise HTTPException(409, f"Modo '{body.name}' já existe no bloco '{block}'.")
    db.create_failure_mode(system, block, body.name, body.ttf)
    return FailureModeResponse(name=body.name, ttf=body.ttf, block=block, system=system)


@app.get("/systems/{system}/blocks/{block}/modes", response_model=list[FailureModeResponse])
def list_failure_modes(system: str, block: str):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    return [FailureModeResponse(**m) for m in db.list_failure_modes(system, block)]


@app.delete("/systems/{system}/blocks/{block}/modes/{mode}", status_code=204)
def delete_failure_mode(system: str, block: str, mode: str):
    _require_system(system)
    if not db.failure_mode_exists(system, block, mode):
        raise HTTPException(404, f"Modo '{mode}' não existe no bloco '{block}'.")
    db.delete_failure_mode(system, block, mode)


@app.patch("/systems/{system}/blocks/{block}/modes/{mode}/ttf", status_code=200)
def append_failure_mode_ttf(system: str, block: str, mode: str, body: "FailureModeAppend"):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    if not db.failure_mode_exists(system, block, mode):
        raise HTTPException(404, f"Modo '{mode}' não existe no bloco '{block}'.")
    db.append_failure_mode_ttf(system, block, mode, body.ttf)
    modes = db.list_failure_modes(system, block)
    updated = next(m for m in modes if m["name"] == mode)
    return FailureModeResponse(**updated)


# ─────────────────────────────────────────────────────────────────────────────
# GATES
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/systems/{system}/gates", response_model=GateResponse, status_code=201)
def create_gate(system: str, body: GateCreate):
    _require_system(system)
    if db.gate_exists(system, body.name):
        raise HTTPException(409, f"Gate '{body.name}' já existe no sistema '{system}'.")
    db.create_gate(system, body.name, body.type, body.k)
    return GateResponse(name=body.name, type=body.type, k=body.k, system=system)


@app.get("/systems/{system}/gates", response_model=list[GateResponse])
def list_gates(system: str):
    _require_system(system)
    return [GateResponse(**g) for g in db.list_gates(system)]


@app.post("/systems/{system}/gates/{gate}/connect", status_code=204)
def connect_gate(system: str, gate: str, body: GateConnectRequest):
    _require_system(system)
    if not db.gate_exists(system, gate):
        raise HTTPException(404, f"Gate '{gate}' não existe no sistema '{system}'.")

    if body.target_type == "gate":
        if not db.gate_exists(system, body.target):
            raise HTTPException(404, f"Gate destino '{body.target}' não existe.")
        db.connect_gate_to_gate(system, gate, body.target)
    else:
        db.connect_gate_to_system(system, gate)


# ─────────────────────────────────────────────────────────────────────────────
# CALC
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/systems/{system}/calc", response_model=CalcResponse)
def calc(
    system: str,
    t:     float       = Query(...,  gt=0,                description="Instante t para R(t)"),
    bx:    float       = Query(10.0, gt=0, lt=100,        description="Percentil Bx (ex: 10 para B10)"),
    curve: str | None  = Query(None,                      description="Instantes adicionais ex: 500,1000,3000"),
):
    _require_system(system)

    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))

    curve_ts = None
    if curve:
        try:
            curve_ts = [float(x.strip()) for x in curve.split(",")]
        except ValueError:
            raise HTTPException(422, "Parâmetro 'curve' deve ser lista de números separados por vírgula.")

    try:
        result = engine.calc(system, raw, t, bx=bx, curve_ts=curve_ts)
    except RuntimeError as e:
        raise HTTPException(500, str(e))

    # Persiste snapshots para blocos não reparáveis
    if result.blocks_nr:
        snapshot_data = [
            {
                "name":                    b.name,
                "t":                       t,
                "bx":                      bx,
                "R_t":                     b.R_t,
                "mttf":                    b.metrics.mttf,
                "bx_life":                 b.metrics.bx_life,
                "hazard_t":                b.metrics.hazard_t,
                "birnbaum_importance":     b.metrics.birnbaum_importance,
                "criticality_importance":  b.metrics.criticality_importance,
                "R_equipamento":           b.metrics.R_equipamento,
                "R_sistema":               b.metrics.R_sistema,
                "dist":                    b.dist,
                "ad_warn":                 b.ad_warn,
            }
            for b in result.blocks_nr
        ]
        db.save_snapshots(system, snapshot_data)

    return result


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _require_system(name: str):
    if not db.system_exists(name):
        raise HTTPException(404, f"Sistema '{name}' não existe.")
