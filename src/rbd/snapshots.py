"""
Helpers para normalizar snapshots entre Neo4j, TimescaleDB, API e CLI.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


CANONICAL_SNAPSHOT_FIELDS = (
    "time",
    "block",
    "t_analise",
    "bx",
    "R_componente",
    "R_equipamento",
    "R_sistema",
    "F_t",
    "mttf",
    "bx_life",
    "hazard_t",
    "birnbaum_importance",
    "criticality_importance",
    "beta_crow",
    "dist",
    "ad_warn",
    "bayesian",
)


def _first(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    return None


def _time_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def normalize_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    """
    Retorna snapshot no formato canônico usado pela API:
    time, block, t_analise, R_componente, R_equipamento, R_sistema, ...

    Aceita aliases legados como name/t/R_t/timestamp para permitir migração
    gradual de chamadas internas e registros antigos.
    """
    r_component = _first(data, "R_componente", "R_t", "r_componente")
    f_t = _first(data, "F_t")
    if f_t is None and r_component is not None:
        f_t = 1.0 - float(r_component)

    return {
        "time": _time_value(_first(data, "time", "timestamp")),
        "block": _first(data, "block", "name"),
        "t_analise": _first(data, "t_analise", "t"),
        "bx": _first(data, "bx"),
        "R_componente": r_component,
        "R_equipamento": _first(data, "R_equipamento", "r_equipamento"),
        "R_sistema": _first(data, "R_sistema", "r_sistema"),
        "F_t": f_t,
        "mttf": _first(data, "mttf"),
        "bx_life": _first(data, "bx_life"),
        "hazard_t": _first(data, "hazard_t"),
        "birnbaum_importance": _first(data, "birnbaum_importance"),
        "criticality_importance": _first(data, "criticality_importance"),
        "beta_crow": _first(data, "beta_crow"),
        "dist": _first(data, "dist"),
        "ad_warn": bool(_first(data, "ad_warn") or False),
        "bayesian": bool(_first(data, "bayesian") or False),
    }


def require_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    snapshot = normalize_snapshot(data)
    missing = [
        field for field in ("block", "t_analise", "R_componente")
        if snapshot[field] is None
    ]
    if missing:
        raise ValueError(f"Snapshot inválido: campos obrigatórios ausentes: {', '.join(missing)}.")
    return snapshot
