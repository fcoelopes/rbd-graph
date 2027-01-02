"""
main.py — FastAPI app
"""
from __future__ import annotations

import os
import logging
from ipaddress import ip_address
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote
from typing import Literal
from pydantic import BaseModel

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from rbd import db, engine, occurrences, versions, timeline, survival, recurrent, conditional
from rbd.crow_extended import ExtendedStudy, analyze_extended
from rbd.rga import Study, analyze as analyze_rga
from rbd.growth import GrowthSample, pooled_fit
from rbd.portfolio import Catalog, Portfolio, optimize_portfolio
from rbd.continuous_bco import Improvement, improve
from rbd.bco import Allocation, BlockAllocation, allocate, allocate_blocks, block_inputs
from rbd import auth as auth_utils
from rbd import db_auth
from rbd import db_tsdb
from rbd.body_limit import RequestBodyLimitMiddleware
from rbd.idempotency import IdempotencyMiddleware
from rbd.models import (
    ConfidenceRequest, ARINCResponse, ARINCICResponse, SimulationResponse, BlockConnectRequest, BlockCreate, BlockUpdate, BlockCostUpdate, BlockFeasibilityUpdate, BlockResponse,
    CanvasPayload,
    BlockTTFAppend, BlockSuspendedAppend, CriteriaResponse, ComponentCriteria,
    FailureModeCreate, FailureModeUpdate, FailureModeAppend, FailureModeResponse,
    GateConnectRequest, GateCreate, GateInsertAfterRequest, GateParallelBranchRequest, GateParallelWithRequest, GateResponse, GateUpdate,
    SystemConnectRequest,
    SystemCreate, SystemResponse, SystemUpdate,
    AuthRequest, TokenResponse, UserResponse,
    SummaryResponse, CalcResponse, BlockMetrics, RGAMetrics,
)

load_dotenv()
logger = logging.getLogger("rbd.audit")
logger.setLevel(logging.INFO)
if not logger.handlers:
    audit_handler = logging.StreamHandler()
    audit_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(audit_handler)
logger.propagate = False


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


docs_enabled = os.getenv("ENABLE_DOCS", "false").lower() in {"1", "true", "yes", "on"}
app = FastAPI(
    title="RBD Graph Calculator",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
    openapi_url="/openapi.json" if docs_enabled else None,
)
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).split(",")
    if origin.strip()
]
if "*" in cors_origins:
    raise RuntimeError("CORS_ORIGINS não pode usar wildcard '*'. Configure origens explícitas.")
try:
    max_request_body_bytes = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(10 * 1024 * 1024)))
except ValueError as exc:
    raise RuntimeError("MAX_REQUEST_BODY_BYTES deve ser um inteiro positivo.") from exc
if max_request_body_bytes < 1:
    raise RuntimeError("MAX_REQUEST_BODY_BYTES deve ser um inteiro positivo.")
app.add_middleware(IdempotencyMiddleware, max_response_bytes=2 * max_request_body_bytes + 1024)
app.add_middleware(RequestBodyLimitMiddleware, max_bytes=max_request_body_bytes)


def _auth_required() -> bool:
    return os.getenv("AUTH_REQUIRED", "false").lower() in {"1", "true", "yes", "on"}


if _auth_required():
    auth_utils.validate_auth_config()


def _bearer_subject(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        payload = auth_utils.decode_access_token(token)
        if _auth_required() and db_auth.token_is_revoked(str(payload.get("jti", ""))):
            return None
        return str(payload["sub"])
    except ValueError:
        return None


def _security_headers(response: Response, request: Request) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if docs_enabled and request.url.path in {"/docs", "/redoc"}:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com 'unsafe-inline'; "
            "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; frame-ancestors 'none'"
        )
    else:
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


async def _rate_limited(request: Request) -> bool:
    limits = {"/auth/login": 10, "/auth/register": 5}
    limit = limits.get(request.url.path)
    if not _auth_required() or request.method != "POST" or limit is None:
        return False
    client_key = request.client.host if request.client else "unknown"
    if os.getenv("TRUST_PROXY_HEADERS", "false").lower() in {"1", "true", "yes", "on"}:
        forwarded_ip = request.headers.get("X-Real-IP")
        if forwarded_ip:
            try:
                client_key = str(ip_address(forwarded_ip))
            except ValueError:
                pass
    return await run_in_threadpool(db_auth.check_auth_rate_limit, client_key, request.url.path, limit)


@app.middleware("http")
async def require_jwt_when_enabled(request, call_next):
    if await _rate_limited(request):
        return _security_headers(
            JSONResponse(status_code=429, content={"detail": "Muitas tentativas. Aguarde 60 segundos."}), request,
        )
    subject = None
    if _auth_required() and request.method != "OPTIONS":
        public_paths = {"/", "/health", "/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"}
        if docs_enabled:
            public_paths.update({"/docs", "/redoc", "/openapi.json"})
        if request.url.path not in public_paths:
            subject = _bearer_subject(request.headers.get("Authorization"))
            if not subject:
                return _security_headers(
                    JSONResponse(status_code=401, content={"detail": "Token JWT ausente ou inválido."}), request,
                )
        parts = request.url.path.split("/")
        if subject and len(parts) >= 3 and parts[1] == "systems" and parts[2]:
            system_name = unquote(parts[2])
            if not db.system_owned_by(system_name, subject):
                return _security_headers(
                    JSONResponse(status_code=404, content={"detail": "Sistema não encontrado."}), request,
                )
    elif request.headers.get("Authorization"):
        subject = _bearer_subject(request.headers.get("Authorization"))

    request.state.auth_subject = subject
    response = await call_next(request)
    if request.url.path.startswith("/systems") or request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        logger.info(
            "security_audit subject=%s method=%s path=%s status=%s",
            subject or "anonymous", request.method, request.url.path, response.status_code,
        )
    return _security_headers(response, request)


if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "Idempotency-Key"],
    )

@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.post("/auth/register", response_model=TokenResponse, status_code=201)
def register(body: AuthRequest, response: Response):
    try:
        user = db_auth.create_user(body.username, body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "unique" in str(exc).lower():
            raise HTTPException(409, "Usuário já existe.")
        raise
    return _create_session(user["username"], response)


@app.post("/auth/login", response_model=TokenResponse)
def login(body: AuthRequest, response: Response):
    user = db_auth.authenticate_user(body.username, body.password)
    if not user:
        raise HTTPException(401, "Usuário ou senha inválidos.")
    return _create_session(user["username"], response)


REFRESH_COOKIE = "rbd_refresh_token"


def _set_refresh_cookie(response: Response, token: str) -> None:
    ttl_days = auth_utils.refresh_token_ttl_days()
    response.set_cookie(
        REFRESH_COOKIE, token, max_age=ttl_days * 24 * 60 * 60,
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "false").lower() in {"1", "true", "yes", "on"},
        samesite="lax", path="/auth",
    )


def _create_session(username: str, response: Response) -> TokenResponse:
    refresh_token = auth_utils.create_refresh_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=auth_utils.refresh_token_ttl_days())
    db_auth.store_refresh_token(username, auth_utils.hash_refresh_token(refresh_token), expires_at)
    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=auth_utils.create_access_token(username), username=username)


@app.post("/auth/refresh", response_model=TokenResponse)
def refresh(request: Request, response: Response):
    old_token = request.cookies.get(REFRESH_COOKIE)
    if not old_token:
        raise HTTPException(401, "Refresh token ausente ou inválido.")
    new_token = auth_utils.create_refresh_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=auth_utils.refresh_token_ttl_days())
    username = db_auth.rotate_refresh_token(
        auth_utils.hash_refresh_token(old_token), auth_utils.hash_refresh_token(new_token), expires_at,
    )
    if not username:
        invalid = JSONResponse(status_code=401, content={"detail": "Refresh token ausente ou inválido."})
        invalid.delete_cookie(REFRESH_COOKIE, path="/auth")
        return invalid
    _set_refresh_cookie(response, new_token)
    return TokenResponse(access_token=auth_utils.create_access_token(username), username=username)


@app.get("/auth/me", response_model=UserResponse)
def me(authorization: str | None = Header(None)):
    subject = _bearer_subject(authorization)
    if not subject:
        raise HTTPException(401, "Token JWT ausente ou inválido.")
    user = db_auth.get_user(subject)
    if not user or not user.get("active"):
        raise HTTPException(401, "Usuário inativo ou inexistente.")
    return UserResponse(username=user["username"])


@app.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, authorization: str | None = Header(None)):
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if refresh_token:
        db_auth.revoke_refresh_token(auth_utils.hash_refresh_token(refresh_token))
    response.delete_cookie(REFRESH_COOKIE, path="/auth")
    if authorization:
        _, _, token = authorization.partition(" ")
        try:
            payload = auth_utils.decode_access_token(token)
            expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
            db_auth.revoke_token(str(payload["jti"]), expires_at)
        except (KeyError, TypeError, ValueError):
            pass
    response.status_code = 204
    return response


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
def create_system(body: SystemCreate, authorization: str | None = Header(None)):
    if db.system_exists(body.name):
        raise HTTPException(409, f"Sistema '{body.name}' já existe.")
    owner = _bearer_subject(authorization) if _auth_required() else None
    created = db.create_system(body.name, owner) if owner else db.create_system(body.name)
    return SystemResponse(**created)


@app.get("/systems", response_model=list[SystemResponse])
def list_systems(authorization: str | None = Header(None)):
    owner = _bearer_subject(authorization) if _auth_required() else None
    systems = db.list_systems(owner) if owner else db.list_systems()
    return [SystemResponse(**system) for system in systems]


@app.patch("/systems/{name}", response_model=SystemResponse, status_code=200)
def update_system(name: str, body: SystemUpdate):
    if not db.system_exists(name):
        raise HTTPException(404, f"Sistema '{name}' não existe.")
    if body.name != name and db.system_exists(body.name):
        raise HTTPException(409, f"Sistema '{body.name}' já existe.")
    updated = db.update_system(name, body.name)
    if not updated:
        raise HTTPException(404, f"Sistema '{name}' não existe.")
    return SystemResponse(**updated)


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
def get_system_topology(system: str, expanded: bool = Query(True, description="Expande referências a subsistemas.")):
    return _load_graph_or_400(system, expand_systems=expanded)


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
                    body.model_type, observation_end=body.observation_end,
                    crow_scenario=body.crow_scenario)
    if body.corrective_cost is not None:
        db.update_block_corrective_cost(system, body.name, body.corrective_cost)
    return BlockResponse(
        name=body.name, model_type=body.model_type, observation_end=body.observation_end,
        crow_scenario=body.crow_scenario,
        failure_process=body.failure_process, repair_process=body.repair_process,
        ttf=body.ttf, suspended=body.suspended,
        repairable=body.repairable, repair_times=body.repair_times,
        repair_policy=body.repair_policy,
        repair_effectiveness_q=body.repair_effectiveness_q or 0.0,
        feasibility=body.feasibility, r_max=body.r_max,
        custo_pmm=body.custo_pmm, codigo_bom=body.codigo_bom,
        corrective_cost=body.corrective_cost,
        system=system,
    )


@app.get("/systems/{system}/blocks", response_model=list[BlockResponse])
def list_blocks(system: str):
    _require_system(system)
    return [BlockResponse(**b) for b in db.list_blocks(system)]


@app.patch("/systems/{system}/blocks/{block}", response_model=BlockResponse, status_code=200)
def update_block(system: str, block: str, body: BlockUpdate):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    next_name = body.name or block
    if next_name != block and db.block_exists(system, next_name):
        raise HTTPException(409, f"Bloco '{next_name}' já existe no sistema '{system}'.")
    data = body.model_dump()
    if body.model_type == "repairable_crow" and "observation_end" not in body.model_fields_set:
        data.pop("observation_end", None)
    if body.model_type == "repairable_crow" and "crow_scenario" not in body.model_fields_set:
        data.pop("crow_scenario", None)
    updated = db.update_block(system, block, data)
    if not updated and "observation_end" not in data:
        raise HTTPException(422, "Revise a exposição salva antes de atualizar as falhas.")
    if not updated:
        raise HTTPException(409, "Preserve os dados vinculados. Edite tempos e reparos em Registrar falha.")
    return BlockResponse(**updated)


class LifetimeDistributionUpdate(BaseModel):
    distribution: Literal["weibull", "exponential", "normal", "lognormal"] | None


def _lifetime_diagnostic_data(system: str, block: str, mode: str | None):
    _require_system(system)
    asset = next((b for b in db.list_blocks(system) if b["name"] == block), None)
    if asset is None:
        raise HTTPException(404, "Bloco não encontrado.")
    modes = db.list_failure_modes(system, block)
    if asset.get("model_type") == "repairable_crow":
        raise HTTPException(422, "Crow-AMSAA exige um diagnóstico específico de processo reparável.")
    if mode is None:
        if modes or asset.get("model_type") in ("failure_modes", "repairable_failure_modes"):
            raise HTTPException(422, "Selecione um modo de falha para avaliar o ajuste.")
        return asset, asset.get("ttf") or [], asset.get("suspended") or [], False
    item = next((m for m in modes if m["name"] == mode), None)
    if not item:
        raise HTTPException(404, "Modo de falha não encontrado.")
    # Mesmo tratamento dos riscos competitivos do motor.
    censored = list(item.get("suspended") or [])
    censored.extend(t for other in modes if other["name"] != mode for t in other.get("ttf") or [])
    return item, item.get("ttf") or [], censored, bool(db.load_prior(system, block, mode))


@app.get("/systems/{system}/blocks/{block}/fit-diagnostics")
def fit_diagnostics(system: str, block: str, mode: str | None = Query(None)):
    from rbd.fit_diagnostics import lifetime_diagnostics

    item, ttf, censored, has_prior = _lifetime_diagnostic_data(system, block, mode)
    try:
        return lifetime_diagnostics(ttf, censored, item.get("selected_distribution"), has_prior=has_prior)
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.put("/systems/{system}/blocks/{block}/fit-diagnostics")
def select_lifetime_distribution(system: str, block: str, body: LifetimeDistributionUpdate, mode: str | None = Query(None)):
    _, ttf, censored, _ = _lifetime_diagnostic_data(system, block, mode)
    if body.distribution is not None:
        try:
            from rbd.fit_diagnostics import lifetime_diagnostics
            diagnostic = lifetime_diagnostics(ttf, censored, body.distribution)
            if not diagnostic["selected_available"]:
                raise ValueError("Distribuição indisponível para estes dados.")
        except (ValueError, RuntimeError, ArithmeticError) as exc:
            raise HTTPException(422, str(exc)) from exc
    if not db.set_lifetime_distribution(system, block, body.distribution, mode):
        raise HTTPException(404, "Bloco ou modo não encontrado.")
    return {"selected_distribution": body.distribution}


@app.delete("/systems/{system}/blocks/{block}", status_code=204)
def delete_block(system: str, block: str):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    db.delete_block(system, block)


@app.get("/systems/{system}/blocks/{block}/occurrences", response_model=occurrences.Journal)
def get_occurrences(system: str, block: str, mode: str | None = None):
    return _journal(system, block, mode)


@app.put("/systems/{system}/blocks/{block}/occurrences", status_code=204)
def save_occurrences(system: str, block: str, body: occurrences.Journal, mode: str | None = None):
    _journal(system, block, mode, body)


def _journal(system, block, mode, body=None):
    _require_system(system)
    try:
        return occurrences.access(system, block, mode, body)
    except occurrences.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, "Bloco ou modo não encontrado.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.patch("/systems/{system}/blocks/{block}/ttf", response_model=BlockResponse, status_code=200)
def append_block_ttf(system: str, block: str, body: BlockTTFAppend):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    updated = db.append_block_ttf(system, block, body.ttf)
    if not updated:
        raise HTTPException(422, "Revise o encerramento por tempo antes de acrescentar novas falhas.")
    return BlockResponse(**updated)


@app.patch("/systems/{system}/blocks/{block}/suspended", response_model=BlockResponse, status_code=200)
def append_block_suspended(system: str, block: str, body: BlockSuspendedAppend):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    current = next((item for item in db.list_blocks(system) if item["name"] == block), None)
    if current and current.get("model_type") in {"repairable_crow", "failure_modes", "repairable_failure_modes"}:
        raise HTTPException(400, "Este modelo não aceita suspensões diretas. Use modos de falha quando aplicável.")
    updated = db.append_block_suspended(system, block, body.suspended)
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
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))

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
            availability=b.R_t if result.availability is not None else None,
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
            R_t=b.R_t,
            F_t=1.0 - b.R_t,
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
        importance_basis=result.metrics.metric_type,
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
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
    try:
        return engine.optimize_allocation(system, raw, t, r_target)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    except Exception:
        logger.exception("Falha interna na otimização do sistema %s", system)
        raise HTTPException(500, "Erro interno do servidor.")


@app.get("/systems/{system}/importance-curve")
def importance_curve(
    system:   str,
    n_points: int = Query(50, ge=10, le=200, description="Número de pontos na curva"),
):
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
    try:
        return engine.importance_curve(system, raw, n_points)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.put("/systems/{system}/blocks/{block}/improvements", response_model=Catalog)
def update_improvements(system: str, block: str, body: Catalog):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, "Bloco não encontrado.")
    if not db.save_catalog(system, block, body.model_dump()):
        raise HTTPException(409, "Cadastro alterado em outra sessão. Reabra o BCO.")
    return body.model_copy(update={"revision": body.revision + 1})


@app.get("/systems/{system}/bco/inputs")
def bco_inputs(system: str):
    _require_system(system)
    return block_inputs(db.list_blocks(system))


@app.post("/systems/{system}/bco")
def optimize_interventions(system: str, body: Allocation | BlockAllocation | Improvement | Portfolio):
    """Compare intervention portfolios without modifying asset records."""
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
    try:
        if isinstance(body, Portfolio):
            return optimize_portfolio(raw, body, db.list_blocks(system))
        if isinstance(body, Improvement):
            return improve(raw, body, db.list_blocks(system))
        if isinstance(body, BlockAllocation):
            return allocate_blocks(raw, body, db.list_blocks(system))
        return allocate(raw, body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/systems/{system}/arinc", response_model=ARINCResponse)
def arinc_allocation(
    system:      str,
    t:           float = Query(..., gt=0, description="Instante t para cálculo do MTTF atual"),
    mtbf_target: float = Query(..., gt=0, description="MTBF alvo do sistema em horas (ex: 50000)"),
):
    """
    Alocação ARINC — distribui o requisito de MTBF do sistema entre os blocos
    proporcionalmente às suas taxas históricas de falha.

    Em série: W_i = λ_histórica_i → λ_i_alvo = (W_i / ΣW_i) × λ_system_req.
    Em paralelo/k-n, as proporções são conservadas e a meta é resolvida
    na topologia real, usando taxas exponenciais equivalentes no instante t.

    O campo `gap` por bloco indica a diferença entre MTBF alvo e MTBF atual:
    - gap > 0 → bloco precisa melhorar (revisar periodicidade do plano PM)
    - gap < 0 → bloco já supera a meta (pode relaxar frequência de manutenção)
    """
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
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
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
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
    n_workers:      int   = Query(-1,                          description="Workers paralelos (-1 = automático, até 8)"),
    seed:           int | None = Query(None,                   description="Semente para reprodutibilidade"),
):
    """
    Simulação RAM via Monte Carlo — eventos discretos com reparo.

    Usa as distribuições já ajustadas nos blocos via rbd calc como input —
    fecha o ciclo SAP PM → fitting → simulação sem re-entrada de parâmetros.

    KPIs retornados:
    - R_mean com IC: missão sem interrupção sistêmica, permitindo retornos
    - A(t) com IC: disponibilidade instantânea
    - A_mean/A_p_lo/A_p_hi: média e percentis das trajetórias
    - M(t): CDF dos tempos de reparo (maintainability)
    - ENF: número esperado de falhas por bloco e sistema
    - MTTR_sim: MTTR médio observado na simulação
    - MTTF_sim vs MTTF_analítico: validação cruzada por bloco

    Os ajustes são feitos ao iniciar a simulação. Crow parte da idade operacional observada.
    """
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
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
    raw = _load_graph_or_400(system)
    try:
        from rbd.diagram import generate_rbd_svg, collect_diagram_metrics
        diagram_raw = _canvas_analysis_raw(system, raw)
        metrics, R_sys = collect_diagram_metrics(diagram_raw, t)
        svg = generate_rbd_svg(system, diagram_raw, t, metrics, R_sys)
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
    T_missao:    float | None  = Query(None, gt=0,  description="Horizonte da simulação RAM; padrão: 2 × t"),
    n_points:    int           = Query(24,   ge=10, le=200, description="Pontos nas curvas RAM"),
    confidence:  float         = Query(0.90, gt=0, lt=1.0, description="Nível do intervalo de confiança RAM"),
    n_workers:   int           = Query(-1, description="Workers da simulação RAM"),
    seed:        int | None    = Query(None, description="Semente RAM para reprodutibilidade"),
    analyst:     str           = Query("",          description="Nome do analista"),
    company:     str           = Query("",          description="Empresa / Unidade"),
    maintenance_block: str | None = Query(None, description="Bloco para análise do custo de substituição por idade"),
    max_interval: float | None = Query(None, gt=0, deprecated=True, description="Legado, sem efeito sobre a busca"),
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
    raw = _load_graph_or_400(system)
    try:
        from rbd.diagram import generate_rbd_svg, generate_rbd_detail_svgs, collect_diagram_metrics
        from rbd.report  import generate_report_pdf
        from rbd.engine  import arinc_ic_allocation, build_tree_analytic, _collect_nodes, summary
        from rbd.engine_sim import simulate_ram

        diagram_raw = _canvas_analysis_raw(system, raw)
        maintenance_data = None
        if maintenance_block is not None:
            from rbd.maintenance_cost import analyze_maintenance_cost
            maintenance_data = [analyze_maintenance_cost(
                diagram_raw, maintenance_block, max_interval,
            )]
        elif diagram_raw.get("root_gate"):
            from rbd.maintenance_cost import analyze_configured_maintenance_costs
            maintenance_data = analyze_configured_maintenance_costs(
                diagram_raw, max_interval
            )
        metrics, R_sys = collect_diagram_metrics(diagram_raw, t)
        svg_str = generate_rbd_svg(system, diagram_raw, t, metrics, R_sys)
        diagram_details = generate_rbd_detail_svgs(system, diagram_raw, t, metrics)
        try:
            summary_data = summary(system, diagram_raw, t).model_dump()
        except (ValueError, RuntimeError):
            summary_data = None
        reliability_chart_data = None
        if not (metrics and all(m.get("repairable") for m in metrics.values())):
            try:
                root = build_tree_analytic(diagram_raw)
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
                ar = arinc_ic_allocation(system, diagram_raw, t, 1.0/mtbf_target, f_max)
                arinc_data = ar.model_dump()
            except ValueError as e:
                arinc_data = {
                    "error": str(e),
                    "mtbf_system_req": mtbf_target,
                    "feasibility_threshold": f_max,
                }

        sim_data = None
        if n_sim > 0:
            sim_data = simulate_ram(
                system,
                diagram_raw,
                T_missao=T_missao if T_missao is not None else t * 2,
                n_sim=n_sim,
                n_points=n_points,
                confidence=confidence,
                n_workers=n_workers,
                seed=seed,
            )

        pdf_bytes = generate_report_pdf(
            system_name = system,
            t           = t,
            svg_str     = svg_str,
            metrics     = metrics,
            R_sys       = R_sys,
            arinc_data  = arinc_data,
            sim_data    = sim_data,
            reliability_chart_data = reliability_chart_data,
            summary_data = summary_data,
            diagram_details = diagram_details,
            maintenance_data = maintenance_data,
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

@app.get("/systems/{system}/maintenance-cost")
def maintenance_cost(
    system: str,
    block: str = Query(..., min_length=1),
    max_interval: float | None = Query(None, gt=0, deprecated=True, description="Legado, sem efeito sobre a busca"),
):
    """Custo ótimo de substituição preventiva por idade para um bloco."""
    from rbd.maintenance_cost import analyze_maintenance_cost

    raw = _load_graph_or_400(system)
    try:
        return analyze_maintenance_cost(
            _canvas_analysis_raw(system, raw), block, max_interval
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


_VERSION_PATH = "/systems/{system}/blocks/{block}/versions"


@app.get(_VERSION_PATH)
def block_versions(system: str, block: str):
    _require_system(system)
    with db.session() as session:
        return versions.history(session, system, block)


@app.post(_VERSION_PATH + "/{version}/baseline")
def create_baseline(system: str, block: str, version: str, body: versions.Baseline):
    _require_system(system)
    with db.session() as session:
        label = versions.mark(session, system, block, version, body.name)
    if not label:
        raise HTTPException(409, "Confira a versão e use um nome de baseline ainda disponível.")
    return {"baseline": label}


@app.get(_VERSION_PATH + "/{version}")
def frozen_version(system: str, block: str, version: str):
    _require_system(system)
    try:
        with db.session() as session:
            run = versions.load(session, system, block, version)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if not run:
        raise HTTPException(404, "Versão indisponível para este bloco.")
    return run


@app.get(_VERSION_PATH + "/{version}/timeline")
def version_timeline(system: str, block: str, version: str):
    run = frozen_version(system, block, version)
    try:
        return timeline.build(run, block_versions(system, block), version)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get(_VERSION_PATH + "/{version}/recurrent")
def recurrent_dataset(system: str, block: str, version: str, fleet: bool = False):
    try:
        return recurrent.dataset(frozen_version(system, block, version), fleet)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/systems/analysis/recurrent")
def recurrent_analysis(body: recurrent.Study):
    try:
        return recurrent.analyze(body)
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get(_VERSION_PATH + "/{version}/survival")
def survival_dataset(system: str, block: str, version: str):
    try:
        return survival.dataset(frozen_version(system, block, version))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/systems/analysis/survival")
def survival_analysis(body: survival.Study):
    try:
        return survival.analyze(body)
    except (ValueError, FloatingPointError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/systems/analysis/bocpd")
def analyze_series(body: timeline.Detection):
    try:
        return body.analyze()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post(_VERSION_PATH + "/{version}/replay")
def replay_version(system: str, block: str, version: str):
    run = frozen_version(system, block, version)
    try:
        return versions.replay(run)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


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
    current = next((item for item in db.list_blocks(system) if item["name"] == block), None)
    if current and current.get("corrective_cost") is not None and body.custo_pmm >= current["corrective_cost"]:
        raise HTTPException(400, "O custo PMM deve ser menor que o custo corretivo cadastrado.")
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
    db.connect_block_to_gate(system, block, body.gate, body.position)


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
    return FailureModeResponse(name=body.name, ttf=body.ttf, suspended=body.suspended, block=block, system=system)


@app.get("/systems/{system}/blocks/{block}/modes", response_model=list[FailureModeResponse])
def list_failure_modes(system: str, block: str):
    _require_system(system)
    if not db.block_exists(system, block):
        raise HTTPException(404, f"Bloco '{block}' não existe.")
    return [FailureModeResponse(**m) for m in db.list_failure_modes(system, block)]


@app.patch("/systems/{system}/blocks/{block}/modes/{mode}", response_model=FailureModeResponse)
def update_failure_mode(system: str, block: str, mode: str, body: FailureModeUpdate):
    _require_system(system)
    if not db.block_exists(system, block) or not db.failure_mode_exists(system, block, mode):
        raise HTTPException(404, f"Modo '{mode}' não existe no bloco '{block}'.")
    if body.name != mode and db.failure_mode_exists(system, block, body.name):
        raise HTTPException(409, f"Modo '{body.name}' já existe no bloco '{block}'.")
    updated = db.update_failure_mode(system, block, mode, body.name, body.ttf, body.suspended)
    if not updated:
        raise HTTPException(409, "Preserve os dados vinculados. Edite tempos e reparos em Registrar falha.")
    return FailureModeResponse(**updated)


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


@app.patch("/systems/{system}/gates/{gate}", response_model=GateResponse, status_code=200)
def update_gate(system: str, gate: str, body: GateUpdate):
    _require_system(system)
    if not db.gate_exists(system, gate):
        raise HTTPException(404, f"Gate '{gate}' não existe.")
    next_name = body.name or gate
    if next_name != gate and db.gate_exists(system, next_name):
        raise HTTPException(409, f"Gate '{next_name}' já existe no sistema '{system}'.")
    updated = db.update_gate(system, gate, body.type, body.k, next_name)
    if not updated:
        raise HTTPException(404, f"Gate '{gate}' não existe.")
    return GateResponse(**updated)


@app.delete("/systems/{system}/gates/{gate}", status_code=204)
def delete_gate(system: str, gate: str):
    _require_system(system)
    if not db.gate_exists(system, gate):
        raise HTTPException(404, f"Gate '{gate}' não existe.")
    db.delete_gate(system, gate)


@app.post("/systems/{system}/gates/{gate}/connect", status_code=204)
def connect_gate(system: str, gate: str, body: GateConnectRequest, authorization: str | None = Header(None)):
    _require_system(system)
    if not db.gate_exists(system, gate):
        raise HTTPException(404, f"Gate '{gate}' não existe no sistema '{system}'.")

    if body.target_type == "gate":
        if not db.gate_exists(system, body.target):
            raise HTTPException(404, f"Gate destino '{body.target}' não existe.")
        db.connect_gate_to_gate(system, gate, body.target, body.position)
    elif body.target == system:
        db.connect_gate_to_system(system, gate)
    else:
        if not db.system_exists(body.target):
            raise HTTPException(404, f"Sistema filho '{body.target}' não existe.")
        owner = _bearer_subject(authorization) if _auth_required() else None
        if owner and not db.system_owned_by(body.target, owner):
            raise HTTPException(404, f"Sistema filho '{body.target}' não existe.")
        if db.system_reference_would_cycle(system, body.target):
            raise HTTPException(409, f"Conectar '{body.target}' em '{system}' criaria ciclo.")
        db.connect_system_to_gate(system, body.target, gate)


@app.post("/systems/{system}/gates/{gate}/parallel-branch", status_code=201)
def create_parallel_branch(system: str, gate: str, body: GateParallelBranchRequest):
    _require_system(system)
    if body.parallel_gate == body.series_gate or gate in (body.parallel_gate, body.series_gate):
        raise HTTPException(422, "Os gates devem ter nomes diferentes.")
    try:
        db.wrap_gate_in_parallel(system, gate, body.parallel_gate, body.series_gate)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"parallel_gate": body.parallel_gate, "series_gate": body.series_gate}


@app.post("/systems/{system}/gates/{gate}/parallel-with", status_code=201)
def parallel_with_existing_gate(system: str, gate: str, body: GateParallelWithRequest):
    _require_system(system)
    if len({gate, body.other_gate, body.parallel_gate}) != 3:
        raise HTTPException(422, "Os gates devem ter nomes diferentes.")
    try:
        db.place_existing_gates_in_parallel(system, gate, body.other_gate, body.parallel_gate)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"parallel_gate": body.parallel_gate, "other_gate": body.other_gate}


@app.post("/systems/{system}/gates/{gate}/insert-after", status_code=204)
def insert_gate_after(system: str, gate: str, body: GateInsertAfterRequest):
    _require_system(system)
    if not db.gate_exists(system, gate):
        raise HTTPException(404, f"Gate '{gate}' não existe no sistema '{system}'.")
    if not db.gate_exists(system, body.gate):
        raise HTTPException(404, f"Gate novo '{body.gate}' não existe no sistema '{system}'.")
    if gate == body.gate:
        raise HTTPException(409, "Gate novo não pode ser o mesmo gate anterior.")
    try:
        db.insert_gate_after(system, gate, body.gate)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/systems/{system}/systems/{child_system}/connect", status_code=204)
def connect_child_system(
    system: str,
    child_system: str,
    body: SystemConnectRequest,
    authorization: str | None = Header(None),
):
    _require_system(system)
    if not db.system_exists(child_system):
        raise HTTPException(404, f"Sistema filho '{child_system}' não existe.")
    owner = _bearer_subject(authorization) if _auth_required() else None
    if owner and not db.system_owned_by(child_system, owner):
        raise HTTPException(404, f"Sistema filho '{child_system}' não existe.")
    if not db.gate_exists(system, body.gate):
        raise HTTPException(404, f"Gate '{body.gate}' não existe no sistema '{system}'.")
    if db.system_reference_would_cycle(system, child_system):
        raise HTTPException(409, f"Conectar '{child_system}' em '{system}' criaria ciclo.")
    db.connect_system_to_gate(system, child_system, body.gate)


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


def _resolve_analysis_time(t: float | None, tempo: float | None) -> float:
    if t is None and tempo is None:
        raise HTTPException(422, "Informe o tempo de análise em 't' ou 'tempo'.")
    if t is not None and tempo is not None and t != tempo:
        raise HTTPException(422, "Use apenas um tempo de análise: 't' ou 'tempo'.")
    if t is not None:
        return t
    assert tempo is not None
    return tempo


def _canvas_analysis_raw(system: str, raw: dict) -> dict:
    from rbd.diagram import raw_ordered_by_canvas

    canvas = db.get_canvas(system)
    if canvas.get("version") == 4 or canvas.get("interpretation") == "graph":
        return raw
    return raw_ordered_by_canvas(raw, canvas) or raw


@app.get("/systems/{system}/summary", response_model=SummaryResponse)
def system_summary(
    system: str,
    t: float | None = Query(None, gt=0, description="Instante t para R(t)"),
    tempo: float | None = Query(None, gt=0, description="Alias de 't' para o tempo de análise"),
):
    """Visão hierárquica do sistema por equipamento."""
    t = _resolve_analysis_time(t, tempo)
    raw = _load_graph_or_400(system)
    raw = _canvas_analysis_raw(system, raw)
    try:
        return engine.summary(system, raw, t)
    except RuntimeError as e:
        raise HTTPException(500, str(e))


@app.post("/systems/analysis/rga/extended")
def crow_extended_study(body: ExtendedStudy):
    """Projeção de ações corretivas de uma fase, sem persistência."""
    try:
        return analyze_extended(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ArithmeticError as exc:
        raise HTTPException(422, "Revise a escala dos tempos e fatores.") from exc


@app.post("/systems/analysis/rga")
def rga_study(body: Study):
    """Estudo independente de eventos individuais em horas acumuladas."""
    try:
        return analyze_rga(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ArithmeticError as exc:
        raise HTTPException(422, "Escala numérica inválida. Revise os tempos.") from exc


@app.post("/systems/analysis/crow")
def growth_analysis(body: GrowthSample):
    """Independent, non-persistent analysis of grouped or fleet data."""
    try:
        return pooled_fit(body)
    except (ArithmeticError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/systems/{system}/confidence", response_model=CalcResponse)
def confidence_analysis(system: str, body: ConfidenceRequest):
    """Reanalyse saved data without persisting snapshots or updating priors."""
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
    try:
        return engine.calc(system, raw, **body.model_dump())
    except (ArithmeticError, ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc


def _snapshot_importance(metrics: BlockMetrics | RGAMetrics, basis: str) -> dict[str, float | None]:
    """Snapshots describe reliability. Legacy scalars follow the primary metric."""
    pair = metrics.reliability_importance
    if pair is not None:
        return {"birnbaum_importance": pair.birnbaum, "criticality_importance": pair.criticality}
    if basis == "reliability":
        return {
            "birnbaum_importance": metrics.birnbaum_importance,
            "criticality_importance": metrics.criticality_importance,
        }
    return {"birnbaum_importance": None, "criticality_importance": None}


@app.post("/systems/{system}/conditional-rbd")
def conditional_rbd(system: str, body: conditional.Scenario):
    raw = _canvas_analysis_raw(system, _load_graph_or_400(system))
    try:
        return conditional.calculate(raw, body)
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/systems/{system}/calc", response_model=CalcResponse)
def calc(
    system: str,
    t:     float | None = Query(None, gt=0,               description="Instante t para R(t)"),
    tempo: float | None = Query(None, gt=0,               description="Alias de 't' para o tempo de análise"),
    bx:    float       = Query(10.0, gt=0, lt=100,        description="Percentil Bx (ex: 10 para B10)"),
    curve: str | None  = Query(None,                      description="Instantes adicionais ex: 500,1000,3000"),
):
    t = _resolve_analysis_time(t, tempo)
    with versions.capture() as context:
        raw = _canvas_analysis_raw(system, _load_graph_or_400(system))

    curve_ts = None
    if curve:
        values = [x.strip() for x in curve.split(",") if x.strip()]
        if len(values) > 100:
            raise HTTPException(422, "Parâmetro 'curve' aceita no máximo 100 pontos.")
        try:
            curve_ts = [float(x) for x in values]
            if any(not (0 < value < float("inf")) for value in curve_ts):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Parâmetro 'curve' deve conter números positivos e finitos.")

    try:
        result = engine.calc(system, raw, t, bx=bx, curve_ts=curve_ts)
    except ValueError as e:
        raise HTTPException(422, str(e))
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
                **_snapshot_importance(b.metrics, result.metrics.metric_type),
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
                "R_componente":            b.R_t,
                "R_equipamento":           None,
                "R_sistema":               result.R,
                "mttf":                    b.metrics.mttf_at_t,
                "bx_life":                 None,
                "hazard_t":                b.metrics.intensity_at_t,
                **_snapshot_importance(b.metrics, result.metrics.metric_type),
                "beta_crow":               b.metrics.beta,
                "dist":                    b.model,
                "ad_warn":                 False,
                "bayesian":                False,
            }
            for b in result.blocks_r
        ]

        if snapshot_data:
            run = versions.freeze(system, raw, t, bx, curve_ts, context, result)
            snapshot_data[0]["_run"] = run
            if db.save_snapshots(system, snapshot_data) is not False:
                db_tsdb.save_snapshots(system, snapshot_data)

    # Salva priors Bayesianos calculados no mesmo fitting, sem reconstruir a árvore.
    for update in result._prior_updates:
        db.save_prior(system, update["block"], update["mode"], update["prior"])

    return result


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _require_system(name: str) -> None:
    if not db.system_exists(name):
        raise HTTPException(404, f"Sistema '{name}' não existe.")


def _load_graph_or_400(system: str, *, expand_systems: bool = True) -> dict:
    _require_system(system)
    try:
        if expand_systems:
            return db.load_graph(system)
        return db.load_graph(system, expand_systems=False)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
