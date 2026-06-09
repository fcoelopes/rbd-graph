"""
main.py — FastAPI app
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from rbd import db, engine
from rbd import auth as auth_utils
from rbd import db_auth
from rbd import db_tsdb
from rbd.models import (
    ARINCResponse, ARINCICResponse, SimulationResponse, SimBlockResult,
    BlockConnectRequest, BlockCreate, BlockCostUpdate, BlockFeasibilityUpdate, BlockResponse,
    CanvasPayload,
    BlockTTFAppend, CriteriaResponse, ComponentCriteria,
    FailureModeCreate, FailureModeAppend, FailureModeResponse,
    GateConnectRequest, GateCreate, GateResponse,
    SystemCreate, SystemResponse,
    AuthRequest, TokenResponse, UserResponse,
    SummaryResponse, CalcResponse,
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
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).split(",")
    if origin.strip()
]
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def _auth_required() -> bool:
    return os.getenv("AUTH_REQUIRED", "false").lower() in {"1", "true", "yes", "on"}


def _bearer_subject(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        return str(auth_utils.decode_access_token(token)["sub"])
    except ValueError:
        return None


@app.middleware("http")
async def require_jwt_when_enabled(request, call_next):
    if not _auth_required():
        return await call_next(request)
    if request.method == "OPTIONS":
        return await call_next(request)
    public_prefixes = ("/auth/", "/docs", "/redoc", "/openapi.json")
    if request.url.path == "/" or request.url.path.startswith(public_prefixes):
        return await call_next(request)
    if _bearer_subject(request.headers.get("Authorization")):
        return await call_next(request)
    return JSONResponse(status_code=401, content={"detail": "Token JWT ausente ou inválido."})


@app.post("/auth/register", response_model=TokenResponse, status_code=201)
def register(body: AuthRequest):
    try:
        user = db_auth.create_user(body.username, body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "unique" in str(exc).lower():
            raise HTTPException(409, "Usuário já existe.")
        raise
    token = auth_utils.create_access_token(user["username"])
    return TokenResponse(access_token=token, username=user["username"])


@app.post("/auth/login", response_model=TokenResponse)
def login(body: AuthRequest):
    user = db_auth.authenticate_user(body.username, body.password)
    if not user:
        raise HTTPException(401, "Usuário ou senha inválidos.")
    token = auth_utils.create_access_token(user["username"])
    return TokenResponse(access_token=token, username=user["username"])


@app.get("/auth/me", response_model=UserResponse)
def me(authorization: str | None = Header(None)):
    subject = _bearer_subject(authorization)
    if not subject:
        raise HTTPException(401, "Token JWT ausente ou inválido.")
    user = db_auth.get_user(subject)
    if not user or not user.get("active"):
        raise HTTPException(401, "Usuário inativo ou inexistente.")
    return UserResponse(username=user["username"])


def _select_reliability_chart_blocks(blocks, metrics: dict, horizon: float, limit: int = 5):
    """Seleciona componentes para curvas R(t), priorizando criticidade."""
    def _chart_rank(block):
        metric = metrics.get(block.name, {})
        ci = float(metric.get("ci") or metric.get("criticality_importance") or 0.0)
        return (ci, 1.0 - block.R(horizon))

    return sorted(blocks, key=_chart_rank, reverse=True)[:limit]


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


@app.get("/systems/{system}/canvas", response_model=CanvasPayload)
def get_system_canvas(system: str):
    _require_system(system)
    return CanvasPayload(**db.get_canvas(system))


@app.put("/systems/{system}/canvas", response_model=CanvasPayload)
def save_system_canvas(system: str, body: CanvasPayload):
    _require_system(system)
    data = body.model_dump()
    db.save_canvas(system, data)
    return CanvasPayload(**data)


@app.get("/systems/{system}/topology")
def get_system_topology(system: str):
    _require_system(system)
    try:
        return db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ─────────────────────────────────────────────────────────────────────────────
# BLOCKS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/systems/{system}/blocks", response_model=BlockResponse, status_code=201)
def create_block(system: str, body: BlockCreate):
    _require_system(system)
    if db.block_exists(system, body.name):
        raise HTTPException(409, f"Bloco '{body.name}' já existe no sistema '{system}'.")
    db.create_block(system, body.name, body.ttf, body.suspended,
                    body.repairable, body.repair_times,
                    body.failure_process, body.repair_process,
                    body.repair_policy, body.repair_effectiveness_q,
                    body.feasibility, body.r_max, body.custo_pmm, body.codigo_bom,
                    body.model_type)
    return BlockResponse(
        name=body.name, model_type=body.model_type,
        failure_process=body.failure_process, repair_process=body.repair_process,
        ttf=body.ttf, suspended=body.suspended,
        repairable=body.repairable, repair_times=body.repair_times,
        repair_policy=body.repair_policy,
        repair_effectiveness_q=body.repair_effectiveness_q or 0.0,
        feasibility=body.feasibility, r_max=body.r_max,
        custo_pmm=body.custo_pmm, codigo_bom=body.codigo_bom,
        system=system,
    )


@app.get("/systems/{system}/blocks", response_model=list[BlockResponse])
def list_blocks(system: str):
    _require_system(system)
    return [BlockResponse(**b) for b in db.list_blocks(system)]


@app.patch("/systems/{system}/blocks/{block}/ttf", response_model=BlockResponse, status_code=200)
def append_block_ttf(system: str, block: str, body: BlockTTFAppend):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    updated = db.append_block_ttf(system, block, body.ttf)
    if not updated:
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    return BlockResponse(**updated)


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
    except Exception as e:
        raise HTTPException(500, f"Falha interna na simulação RAM: {e}")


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


@app.get("/systems/{system}/arinc", response_model=ARINCResponse)
def arinc_allocation(
    system:      str,
    t:           float = Query(..., gt=0, description="Instante t para cálculo do MTTF atual"),
    mtbf_target: float = Query(..., gt=0, description="MTBF alvo do sistema em horas (ex: 50000)"),
):
    """
    Alocação ARINC — distribui o requisito de MTBF do sistema entre os blocos
    proporcionalmente às suas taxas históricas de falha.

    Princípio: W_i = λ_histórica_i → λ_i_alvo = (W_i / ΣW_i) × λ_system_req

    O campo `gap` por bloco indica a diferença entre MTBF alvo e MTBF atual:
    - gap > 0 → bloco precisa melhorar (revisar periodicidade do plano PM)
    - gap < 0 → bloco já supera a meta (pode relaxar frequência de manutenção)
    """
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        lambda_req = 1.0 / mtbf_target
        return engine.arinc_allocation(system, raw, t, lambda_req)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.get("/systems/{system}/arinc-ic", response_model=ARINCICResponse)
def arinc_ic_allocation(
    system:      str,
    t:           float = Query(...,  gt=0,         description="Instante t para avaliação"),
    mtbf_target: float = Query(...,  gt=0,         description="MTBF alvo do sistema em horas"),
    f_max:       float = Query(0.75, gt=0, lt=1.0, description="Limiar de feasibility — blocos acima são excluídos (padrão 0.75)"),
):
    """
    Alocação ARINC-IC — extensão do ARINC que incorpora Criticality Importance
    e Feasibility como critérios de ponderação.

    Peso: W_i = CI(t) × (1 − feasibility_i)   se feasibility_i ≤ f_max
          W_i = 0                               se feasibility_i > f_max (excluído)

    CI captura sensibilidade estrutural (Birnbaum) e frequência de falha
    simultaneamente. Dois outputs por bloco:
    - lambda_target / mtbf_target → meta operacional para o plano PM no SAP
    - R_target / delta_R          → meta de projeto com sinal CAPEX vs OPEX
    """
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        lambda_req = 1.0 / mtbf_target
        return engine.arinc_ic_allocation(system, raw, t, lambda_req, f_max)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))

@app.get("/systems/{system}/simulate", response_model=SimulationResponse)
def simulate(
    system:         str,
    T_missao:       float = Query(...,    gt=0,           description="Horizonte de simulação em horas (ex: 8760 = 1 ano)"),
    n_sim:          int   = Query(10_000, ge=100, le=100_000, description="Número de iterações MCS (padrão 10.000)"),
    n_points:       int   = Query(50,     ge=10,  le=200,     description="Pontos nas curvas R(t) e A(t)"),
    confidence:     float = Query(0.90,   gt=0,   lt=1.0,     description="Nível do IC (padrão 0.90)"),
    n_workers:      int   = Query(-1,                          description="Workers paralelos (-1 = todos os cores)"),
    seed:           int | None = Query(None,                   description="Semente para reprodutibilidade"),
):
    """
    Simulação RAM via Monte Carlo — Fase 1 (renovação perfeita).

    Usa as distribuições já ajustadas nos blocos via rbd calc como input —
    fecha o ciclo SAP PM → fitting → simulação sem re-entrada de parâmetros.

    KPIs retornados:
    - R(t) com IC: confiabilidade do sistema ao longo do horizonte
    - A(t) com IC: disponibilidade instantânea
    - A_mean/A_p_lo/A_p_hi: disponibilidade média com intervalo de confiança
    - M(t): CDF dos tempos de reparo (maintainability)
    - ENF: número esperado de falhas por bloco e sistema
    - MTTR_sim: MTTR médio observado na simulação
    - MTTF_sim vs MTTF_analítico: validação cruzada por bloco

    Pré-requisito: rbd calc deve ter sido executado para ajustar as distribuições.
    """
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        from rbd.engine_sim import simulate_ram
        from rbd.models import SimBlockResult
        result = simulate_ram(
            system_name = system,
            raw         = raw,
            T_missao    = T_missao,
            n_sim       = n_sim,
            n_points    = n_points,
            confidence  = confidence,
            n_workers   = n_workers,
            seed        = seed,
        )
        return SimulationResponse(
            **{k: v for k, v in result.items() if k != "blocks"},
            blocks=[SimBlockResult(**b) for b in result["blocks"]],
        )
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))



@app.get("/systems/{system}/diagram")
def diagram(
    system: str,
    t:      float = Query(..., gt=0, description="Instante t para métricas R(t)"),
):
    """
    Gera o diagrama RBD em SVG — retângulos IEC 61078 com métricas e colorização.

    Retorna SVG inline. Para salvar em arquivo, redirecione a saída:
        curl "http://localhost:8000/systems/{system}/diagram?t=8760" > diagrama.svg
    """
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        from rbd.diagram import generate_rbd_svg, collect_diagram_metrics
        metrics, R_sys = collect_diagram_metrics(raw, t)
        svg = generate_rbd_svg(system, raw, t, metrics, R_sys)
        return Response(content=svg, media_type="image/svg+xml")
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.get("/systems/{system}/report")
def report(
    system:      str,
    t:           float         = Query(...,  gt=0,  description="Instante t para avaliação"),
    mtbf_target: float | None  = Query(None, gt=0,  description="MTBF alvo para ARINC-IC (opcional)"),
    f_max:       float         = Query(0.75, gt=0, lt=1.0, description="Limiar feasibility ARINC-IC"),
    n_sim:       int           = Query(0,    ge=0,  description="Iterações MCS (0 = sem simulação)"),
    analyst:     str           = Query("",          description="Nome do analista"),
    company:     str           = Query("",          description="Empresa / Unidade"),
):
    """
    Gera relatório PDF completo do estudo RBD.

    Seções incluídas automaticamente:
    - Capa com identificação
    - Diagrama RBD (SVG vetorial)
    - Métricas analíticas por componente
    - ARINC-IC (se mtbf_target informado)
    - Simulação RAM (se n_sim > 0)
    """
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        from rbd.diagram import generate_rbd_svg, collect_diagram_metrics
        from rbd.report  import generate_report_pdf
        from rbd.engine  import arinc_ic_allocation, build_tree_analytic, _collect_nodes
        from rbd.engine_sim import simulate_ram

        metrics, R_sys = collect_diagram_metrics(raw, t)
        svg_str = generate_rbd_svg(system, raw, t, metrics, R_sys)
        reliability_chart_data = None
        if not (metrics and all(m.get("repairable") for m in metrics.values())):
            try:
                root = build_tree_analytic(raw)
                blocks_nr = []
                blocks_r = []
                _collect_nodes(root, blocks_nr, blocks_r)
                horizon = t * 10.0
                n_points = 100
                t_points = [horizon * i / (n_points - 1) for i in range(n_points)]
                system_values = [root.R(ti) for ti in t_points]
                selected_blocks = _select_reliability_chart_blocks(blocks_nr, metrics, horizon)
                reliability_chart_data = {
                    "t_points": t_points,
                    "system": system_values,
                    "components": [
                        {
                            "name": b.name,
                            "values": [b.R(ti) for ti in t_points],
                        }
                        for b in selected_blocks
                    ],
                }
            except (RuntimeError, ValueError):
                reliability_chart_data = None

        arinc_data = None
        if mtbf_target:
            try:
                ar = arinc_ic_allocation(system, raw, t, 1.0/mtbf_target, f_max)
                arinc_data = ar.model_dump()
            except ValueError as e:
                arinc_data = {
                    "error": str(e),
                    "mtbf_system_req": mtbf_target,
                    "feasibility_threshold": f_max,
                }

        sim_data = None
        if n_sim > 0:
            sim_data = simulate_ram(system, raw, T_missao=t*2, n_sim=n_sim,
                                    n_points=24, n_workers=-1)

        pdf_bytes = generate_report_pdf(
            system_name = system,
            t           = t,
            svg_str     = svg_str,
            metrics     = metrics,
            R_sys       = R_sys,
            arinc_data  = arinc_data,
            sim_data    = sim_data,
            reliability_chart_data = reliability_chart_data,
            analyst     = analyst,
            company     = company,
        )
        return Response(
            content      = pdf_bytes,
            media_type   = "application/pdf",
            headers      = {"Content-Disposition": f'attachment; filename="{system}_t{t:.0f}.pdf"'},
        )
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))

@app.get("/systems/{system}/blocks/{block}/history")
def block_history(system: str, block: str, limit: int = Query(100, ge=1, le=1000)):
    """
    Série temporal de snapshots de um bloco.
    Fonte preferencial: TimescaleDB (otimizado para séries).
    Fallback: Neo4j.
    """
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")

    # Tenta TimescaleDB primeiro
    series = db_tsdb.load_series(system, block, limit=limit)
    if series is not None:
        return series

    # Fallback: Neo4j
    return db.list_snapshots(system, block)


@app.patch("/systems/{system}/blocks/{block}/cost", status_code=200)
def update_block_cost(system: str, block: str, body: BlockCostUpdate):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    db.update_block_cost(system, block, body.custo_pmm, body.codigo_bom)
    return {"block": block, "custo_pmm": body.custo_pmm, "codigo_bom": body.codigo_bom}


@app.patch("/systems/{system}/blocks/{block}/feasibility", status_code=200)
def update_block_feasibility(system: str, block: str, body: BlockFeasibilityUpdate):
    """
    Atualiza o feasibility de um bloco existente.

    O feasibility expressa a dificuldade de melhoria do componente (0=trivial, ~1=inviável).
    Afeta diretamente:
    - /optimize  → peso na função de custo ReliaSoft (feasibility alto = SLSQP evita melhorar)
    - /arinc-ic  → exclusão do escopo quando feasibility > f_max

    O campo criteria_breakdown é opcional e armazena a decomposição por critério
    usada para derivar o valor (para rastreabilidade).
    """
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    db.update_block_feasibility(system, block, body.feasibility)
    return {
        "block":               block,
        "feasibility":         body.feasibility,
        "criteria_breakdown":  body.criteria_breakdown,
    }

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
    db.create_failure_mode(system, block, body.name, body.ttf, body.suspended)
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

@app.get("/systems/{system}/blocks/{block}/bocpd")
def block_bocpd(
    system:         str,
    block:          str,
    metric:         str   = Query("criticality_importance",
                                  description="Métrica para análise: criticality_importance, birnbaum_importance, R_componente, mttf, beta_crow, ttf"),
    hazard_lambda:  float = Query(50.0, gt=1.0,
                                  description="Duração esperada do run em nº de observações"),
):
    """
    Bayesian Online Changepoint Detection sobre a série temporal de uma métrica.
    Detecta mudanças de regime de degradação (Adams & MacKay, 2007).
    """
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")

    allowed = {"criticality_importance", "birnbaum_importance",
               "R_componente", "R_equipamento", "R_sistema", "mttf", "hazard_t", "beta_crow", "ttf"}
    if metric not in allowed:
        raise HTTPException(400, f"Métrica '{metric}' não permitida. Use: {allowed}")

    if metric == "ttf":
        raw = db.load_graph(system)
        values = _block_ttf_series(raw, block)
        if not values:
            raise HTTPException(404, f"Nenhum TTF persistido para o bloco '{block}'.")
    else:
        # Tenta TimescaleDB primeiro
        series_raw = db_tsdb.load_series(system, block)
        if series_raw is None:
            series_raw = db.list_snapshots(system, block)

        if not series_raw:
            raise HTTPException(404, "Nenhum snapshot encontrado. Execute rbd calc primeiro.")

        values = [float(r[metric]) for r in series_raw if r.get(metric) is not None]

    if len(values) < 3:
        raise HTTPException(400, f"Mínimo 3 snapshots para BOCPD (atual: {len(values)}).")

    result = engine.bocpd(values, hazard_lambda=hazard_lambda)

    if "error" in result:
        raise HTTPException(400, result["error"])

    from rbd.models import BOCPDResponse, RegimeResult
    return BOCPDResponse(
        system=system,
        block=block,
        metric=metric,
        n_points=result["n_points"],
        hazard_lambda=result["hazard_lambda"],
        n_changepoints=result["n_changepoints"],
        detected=result["detected"],
        changepoint_probs=result["changepoint_probs"],
        map_run_lengths=result["map_run_lengths"],
        regimes=[RegimeResult(**r) for r in result["regimes"]],
    )


@app.get("/systems/{system}/bocpd")
def system_bocpd(
    system:        str,
    metric:        str   = Query("criticality_importance"),
    hazard_lambda: float = Query(50.0, gt=1.0),
):
    """BOCPD para todos os blocos de um sistema — identifica qual componente mudou de regime."""
    _require_system(system)

    allowed = {"criticality_importance", "birnbaum_importance", "R_componente", "mttf", "beta_crow", "ttf"}
    if metric not in allowed:
        raise HTTPException(400, f"Métrica '{metric}' não permitida.")

    if metric == "ttf":
        raw = db.load_graph(system)
        by_block = _all_block_ttf_series(raw)
        if not by_block:
            raise HTTPException(404, "Nenhum TTF persistido no sistema.")
    else:
        series_all = db_tsdb.load_system_series(system, metric=metric)
        if not series_all:
            raise HTTPException(404, "Nenhum snapshot encontrado. Execute rbd calc primeiro.")

        # Agrupa por bloco
        from collections import defaultdict
        by_block: dict[str, list[float]] = defaultdict(list)
        for row in series_all:
            if row.get(metric) is not None:
                by_block[row["block"]].append(float(row[metric]))

    results = {}
    for blk, values in by_block.items():
        if len(values) >= 3:
            r = engine.bocpd(values, hazard_lambda=hazard_lambda)
            results[blk] = {
                "n_points":      r["n_points"],
                "n_changepoints": r["n_changepoints"],
                "detected":      r["detected"],
                "regimes":       r["regimes"],
            }

    return {"system": system, "metric": metric, "blocks": results}


def _all_block_ttf_series(raw: dict) -> dict[str, list[float]]:
    by_block: dict[str, list[float]] = {}
    for gate in raw.get("gates", {}).values():
        for child in gate.get("children", []):
            if child.get("kind") == "block":
                values = [float(v) for v in child.get("ttf") or []]
                if values:
                    by_block[child["name"]] = values
    return by_block


def _block_ttf_series(raw: dict, block: str) -> list[float]:
    return _all_block_ttf_series(raw).get(block, [])

@app.get("/systems/{system}/summary", response_model=SummaryResponse)
def system_summary(
    system: str,
    t: float = Query(..., gt=0, description="Instante t para R(t)"),
):
    """Visão hierárquica do sistema por equipamento."""
    _require_system(system)
    try:
        raw = db.load_graph(system)
    except ValueError as e:
        raise HTTPException(400, str(e))
    try:
        return engine.summary(system, raw, t)
    except RuntimeError as e:
        raise HTTPException(500, str(e))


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

    # Persiste snapshots e priors Bayesianos
    if result.blocks_nr or result.blocks_r:
        snapshot_data = [
            {
                "block":                   b.name,
                "t_analise":               t,
                "bx":                      bx,
                "R_componente":            b.R_t,
                "R_equipamento":           b.metrics.R_equipamento,
                "R_sistema":               b.metrics.R_sistema,
                "mttf":                    b.metrics.mttf,
                "bx_life":                 b.metrics.bx_life,
                "hazard_t":                b.metrics.hazard_t,
                "birnbaum_importance":     b.metrics.birnbaum_importance,
                "criticality_importance":  b.metrics.criticality_importance,
                "beta_crow":               None,
                "dist":                    b.dist,
                "ad_warn":                 b.ad_warn,
                "bayesian":                False,
            }
            for b in result.blocks_nr
        ] + [
            {
                "block":                   b.name,
                "t_analise":               t,
                "bx":                      bx,
                "R_componente":            b.metrics.availability,
                "R_equipamento":           None,
                "R_sistema":               result.availability,
                "mttf":                    b.metrics.mttf_at_t,
                "bx_life":                 None,
                "hazard_t":                b.metrics.intensity_at_t,
                "birnbaum_importance":     b.metrics.birnbaum_importance,
                "criticality_importance":  b.metrics.criticality_importance,
                "beta_crow":               b.metrics.beta,
                "dist":                    b.model,
                "ad_warn":                 False,
                "bayesian":                False,
            }
            for b in result.blocks_r
        ]

        if snapshot_data:
            db.save_snapshots(system, snapshot_data)
            db_tsdb.save_snapshots(system, snapshot_data)

    # Salva priors Bayesianos calculados no mesmo fitting, sem reconstruir a árvore.
    for update in result._prior_updates:
        db.save_prior(system, update["block"], update["mode"], update["prior"])

    return result


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _require_system(name: str):
    if not db.system_exists(name):
        raise HTTPException(404, f"Sistema '{name}' não existe.")
