"""db_auth.py — usuários da API persistidos no Postgres/TimescaleDB."""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime, timezone

from rbd.auth import hash_password, verify_password

_pool = None


def _get_pool():
    global _pool
    if _pool is not None:
        return _pool
    import psycopg2.pool

    url = os.getenv("AUTH_DB_URL") or os.getenv("TSDB_URL")
    if not url:
        raise RuntimeError("AUTH_DB_URL ou TSDB_URL não configurado.")
    _pool = psycopg2.pool.ThreadedConnectionPool(minconn=1, maxconn=5, dsn=url)
    ensure_schema()
    return _pool


@contextmanager
def _conn():
    pool = _get_pool()
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def ensure_schema() -> None:
    global _pool
    pool = _pool
    if pool is None:
        return
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS app_users (
                    id              BIGSERIAL PRIMARY KEY,
                    username        TEXT NOT NULL UNIQUE,
                    password_hash   TEXT NOT NULL,
                    created_at      TIMESTAMPTZ NOT NULL,
                    active          BOOLEAN NOT NULL DEFAULT TRUE
                );
            """)
        conn.commit()
    finally:
        pool.putconn(conn)


def create_user(username: str, password: str) -> dict:
    username = username.strip()
    if not username:
        raise ValueError("Usuário é obrigatório.")
    if len(password) < 6:
        raise ValueError("Senha deve ter pelo menos 6 caracteres.")
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO app_users (username, password_hash, created_at, active)
                VALUES (%s, %s, %s, TRUE)
                RETURNING id, username, active, created_at
            """, (username, hash_password(password), datetime.now(timezone.utc)))
            row = cur.fetchone()
            return {"id": row[0], "username": row[1], "active": row[2], "created_at": row[3]}


def authenticate_user(username: str, password: str) -> dict | None:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, username, password_hash, active, created_at
                FROM app_users
                WHERE username = %s
            """, (username.strip(),))
            row = cur.fetchone()
            if not row or not row[3]:
                return None
            if not verify_password(password, row[2]):
                return None
            return {"id": row[0], "username": row[1], "active": row[3], "created_at": row[4]}


def get_user(username: str) -> dict | None:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, username, active, created_at
                FROM app_users
                WHERE username = %s
            """, (username.strip(),))
            row = cur.fetchone()
            if not row:
                return None
            return {"id": row[0], "username": row[1], "active": row[2], "created_at": row[3]}
