"""
db_tsdb.py — TimescaleDB para séries temporais de snapshots.

Responsabilidade: persistir snapshots de métricas após cada rbd calc,
otimizado para queries analíticas de séries temporais (BOCPD, RGA dinâmico).

Coexiste com Neo4j — não substitui. O Neo4j continua como fonte de verdade
da topologia. O TimescaleDB é o destino das séries temporais.
"""

from __future__ import annotations

import os
import logging
from contextlib import contextmanager
from datetime import datetime, timezone

from rbd.snapshots import normalize_snapshot, require_snapshot

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Conexão
# ─────────────────────────────────────────────────────────────────────────────

_pool = None


def _get_pool():
    global _pool
    if _pool is not None:
        return _pool
    try:
        import psycopg2.pool
        url = os.getenv("TSDB_URL")
        if not url:
            return None
        _pool = psycopg2.pool.ThreadedConnectionPool(
            minconn=1, maxconn=5, dsn=url,
            connect_timeout=10, options="-c statement_timeout=30000 -c lock_timeout=5000",
        )
        _ensure_schema()
        return _pool
    except Exception as e:
        logger.warning(f"TimescaleDB não disponível: {e}")
        return None


@contextmanager
def _conn():
    pool = _get_pool()
    if pool is None:
        yield None
        return
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


# ─────────────────────────────────────────────────────────────────────────────
# Schema — criado automaticamente na primeira conexão
# ─────────────────────────────────────────────────────────────────────────────

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    time                    TIMESTAMPTZ     NOT NULL,
    system                  TEXT            NOT NULL,
    block                   TEXT            NOT NULL,
    t_analise               DOUBLE PRECISION NOT NULL,
    bx                      DOUBLE PRECISION,
    R_componente            DOUBLE PRECISION,
    R_equipamento           DOUBLE PRECISION,
    R_sistema               DOUBLE PRECISION,
    F_t                     DOUBLE PRECISION,
    mttf                    DOUBLE PRECISION,
    bx_life                 DOUBLE PRECISION,
    hazard_t                DOUBLE PRECISION,
    birnbaum_importance     DOUBLE PRECISION,
    criticality_importance  DOUBLE PRECISION,
    beta_crow               DOUBLE PRECISION,
    dist                    TEXT,
    ad_warn                 BOOLEAN,
    bayesian                BOOLEAN DEFAULT FALSE
);

SELECT create_hypertable('snapshots', 'time', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_snapshots_system_block
    ON snapshots (system, block, time DESC);
"""


def _ensure_schema():
    with _conn() as conn:
        if conn is None:
            return
        with conn.cursor() as cur:
            cur.execute(_SCHEMA)


# ─────────────────────────────────────────────────────────────────────────────
# Escrita
# ─────────────────────────────────────────────────────────────────────────────

def save_snapshots(system: str, block_results: list[dict]) -> bool:
    """
    Persiste snapshots no TimescaleDB.
    Retorna True se sucesso, False se TimescaleDB não disponível.
    Falha silenciosa — nunca interrompe o fluxo principal.
    """
    try:
        with _conn() as conn:
            if conn is None:
                return False
            with conn.cursor() as cur:
                for raw in block_results:
                    b = require_snapshot(raw)
                    cur.execute("""
                        INSERT INTO snapshots (
                            time, system, block, t_analise, bx,
                            R_componente, R_equipamento, R_sistema, F_t,
                            mttf, bx_life, hazard_t,
                            birnbaum_importance, criticality_importance,
                            beta_crow, dist, ad_warn, bayesian
                        ) VALUES (
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s,
                            %s, %s,
                            %s, %s, %s, %s
                        )
                    """, (
                        datetime.now(timezone.utc),
                        system,
                        b["block"],
                        b["t_analise"],
                        b.get("bx"),
                        b.get("R_componente"),
                        b.get("R_equipamento"),
                        b.get("R_sistema"),
                        b.get("F_t"),
                        b.get("mttf"),
                        b.get("bx_life"),
                        b.get("hazard_t"),
                        b.get("birnbaum_importance"),
                        b.get("criticality_importance"),
                        b.get("beta_crow"),       # β Crow-AMSAA (reparáveis)
                        b.get("dist"),
                        b.get("ad_warn", False),
                        b.get("bayesian", False),
                    ))
        return True
    except Exception as e:
        logger.warning(f"Falha ao salvar snapshot no TimescaleDB: {e}")
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Leitura — série temporal
# ─────────────────────────────────────────────────────────────────────────────

def load_series(
    system: str,
    block:  str,
    limit:  int = 100,
) -> list[dict] | None:
    """
    Retorna a série temporal de snapshots de um bloco, ordenada por tempo.
    Retorna None se TimescaleDB não disponível.
    """
    try:
        with _conn() as conn:
            if conn is None:
                return None
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        time, block, t_analise, bx,
                        R_componente, R_equipamento, R_sistema, F_t,
                        mttf, bx_life, hazard_t,
                        birnbaum_importance, criticality_importance,
                        beta_crow, dist, ad_warn, bayesian
                    FROM snapshots
                    WHERE system = %s AND block = %s
                    ORDER BY time ASC
                    LIMIT %s
                """, (system, block, limit))
                cols = [d[0] for d in cur.description]
                return [
                    normalize_snapshot({
                        c: (v.isoformat() if isinstance(v, datetime) else v)
                        for c, v in zip(cols, row)
                    })
                    for row in cur.fetchall()
                ]
    except Exception as e:
        logger.warning(f"Falha ao carregar série do TimescaleDB: {e}")
        return None


def load_system_series(
    system: str,
    metric: str = "criticality_importance",
    limit:  int = 500,
) -> list[dict] | None:
    """
    Retorna a série temporal de todos os blocos de um sistema para uma métrica.
    Útil para BOCPD e análise comparativa.
    """
    metric_columns = {
        "R_componente": "R_componente",
        "R_equipamento": "R_equipamento",
        "R_sistema": "R_sistema",
        "criticality_importance": "criticality_importance",
        "birnbaum_importance": "birnbaum_importance",
        "beta_crow": "beta_crow",
        "mttf": "mttf",
        "hazard_t": "hazard_t",
    }
    column = metric_columns.get(metric)
    if column is None:
        raise ValueError(f"Métrica '{metric}' não permitida. Use: {set(metric_columns)}")

    try:
        with _conn() as conn:
            if conn is None:
                return None
            with conn.cursor() as cur:
                cur.execute(f"""
                    SELECT time, block, {column}
                    FROM snapshots
                    WHERE system = %s
                    ORDER BY time ASC
                    LIMIT %s
                """, (system, limit))
                cols = [d[0] for d in cur.description]
                return [
                    {c: (v.isoformat() if isinstance(v, datetime) else v)
                     for c, v in zip(cols, row)}
                    for row in cur.fetchall()
                ]
    except Exception as e:
        logger.warning(f"Falha ao carregar série do sistema no TimescaleDB: {e}")
        return None
