"""db_auth.py — usuários da API persistidos no Postgres/TimescaleDB."""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import re
import threading
import time

from rbd.auth import hash_password, password_needs_rehash, verify_password

_pool = None
_schema_lock = threading.Lock()
_pool_lock = threading.Lock()
_cleanup_lock = threading.Lock()
_last_cleanup = 0.0


def _get_pool():
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        import psycopg2.pool

        url = os.getenv("AUTH_DB_URL") or os.getenv("TSDB_URL")
        if not url:
            raise RuntimeError("AUTH_DB_URL ou TSDB_URL não configurado.")
        pool = psycopg2.pool.ThreadedConnectionPool(
            minconn=1, maxconn=5, dsn=url,
            connect_timeout=10, options="-c statement_timeout=30000 -c lock_timeout=5000",
        )
        try:
            ensure_schema(pool)
        except Exception:
            pool.closeall()
            raise
        _pool = pool
        return pool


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


def ensure_schema(pool=None) -> None:
    if pool is None:
        pool = _get_pool()
    if pool is None:
        return
    with _schema_lock:
        conn = pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(736214897)")
                cur.execute("""
                CREATE TABLE IF NOT EXISTS app_users (
                    id              BIGSERIAL PRIMARY KEY,
                    username        TEXT NOT NULL UNIQUE,
                    password_hash   TEXT NOT NULL,
                    created_at      TIMESTAMPTZ NOT NULL,
                    active          BOOLEAN NOT NULL DEFAULT TRUE,
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until    TIMESTAMPTZ
                );
                ALTER TABLE app_users ADD COLUMN IF NOT EXISTS failed_attempts INTEGER NOT NULL DEFAULT 0;
                ALTER TABLE app_users ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ;
                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    jti        TEXT PRIMARY KEY,
                    expires_at TIMESTAMPTZ NOT NULL,
                    revoked_at TIMESTAMPTZ NOT NULL
                );
                CREATE TABLE IF NOT EXISTS refresh_tokens (
                    token_hash       TEXT PRIMARY KEY,
                    user_id          BIGINT NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
                    family_id        UUID NOT NULL,
                    created_at       TIMESTAMPTZ NOT NULL,
                    expires_at       TIMESTAMPTZ NOT NULL,
                    revoked_at       TIMESTAMPTZ,
                    replaced_by_hash TEXT
                );
                CREATE INDEX IF NOT EXISTS refresh_tokens_user_id_idx ON refresh_tokens(user_id);
                CREATE TABLE IF NOT EXISTS auth_rate_attempts (
                    client_key   TEXT NOT NULL,
                    path         TEXT NOT NULL,
                    attempted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS auth_rate_attempts_key_idx
                    ON auth_rate_attempts(client_key, path, attempted_at);
                CREATE INDEX IF NOT EXISTS auth_rate_attempts_time_idx
                    ON auth_rate_attempts(attempted_at);
                CREATE TABLE IF NOT EXISTS idempotency_requests (
                    subject          TEXT NOT NULL,
                    request_key      TEXT NOT NULL,
                    request_hash     TEXT NOT NULL,
                    response_status  INTEGER,
                    response_body    BYTEA,
                    content_type     TEXT,
                    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    PRIMARY KEY (subject, request_key)
                );
                CREATE INDEX IF NOT EXISTS idempotency_requests_created_idx
                    ON idempotency_requests(created_at);
            """)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            pool.putconn(conn)


def check_auth_rate_limit(client_key: str, path: str, limit: int) -> bool:
    """Register an auth attempt atomically across API workers; return True if limited."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (client_key + ":" + path,))
            cur.execute("""
                DELETE FROM auth_rate_attempts
                WHERE attempted_at <= NOW() - INTERVAL '60 seconds'
            """)
            cur.execute("""
                SELECT count(*) FROM auth_rate_attempts
                WHERE client_key = %s AND path = %s
            """, (client_key, path))
            if cur.fetchone()[0] >= limit:
                return True
            cur.execute("""
                INSERT INTO auth_rate_attempts (client_key, path) VALUES (%s, %s)
            """, (client_key, path))
            return False


def reserve_idempotency(subject: str, request_key: str, request_hash: str) -> tuple[str, dict | None]:
    """Reserve a key across workers, or return its completed response."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM idempotency_requests
                WHERE response_status IS NOT NULL
                  AND created_at < NOW() - INTERVAL '24 hours'
            """)
            cur.execute("""
                INSERT INTO idempotency_requests (subject, request_key, request_hash)
                VALUES (%s, %s, %s)
                ON CONFLICT (subject, request_key) DO NOTHING
                RETURNING request_hash
            """, (subject, request_key, request_hash))
            if cur.fetchone() is not None:
                return "new", None
            cur.execute("""
                SELECT request_hash, response_status, response_body, content_type
                FROM idempotency_requests
                WHERE subject = %s AND request_key = %s
            """, (subject, request_key))
            row = cur.fetchone()
            if row is None:
                raise RuntimeError("Reserva de idempotência desapareceu.")
            if row[0] != request_hash:
                return "conflict", None
            if row[1] is None:
                return "pending", None
            return "replay", {
                "status": row[1], "body": bytes(row[2] or b""), "content_type": row[3],
            }


def complete_idempotency(
    subject: str, request_key: str, request_hash: str,
    status: int, body: bytes, content_type: str | None,
) -> None:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE idempotency_requests
                SET response_status = %s, response_body = %s, content_type = %s
                WHERE subject = %s AND request_key = %s AND request_hash = %s
                  AND response_status IS NULL
            """, (status, body, content_type, subject, request_key, request_hash))
            if cur.rowcount != 1:
                raise RuntimeError("Reserva de idempotência não pôde ser finalizada.")


def create_user(username: str, password: str) -> dict:
    username = username.strip()
    if not username:
        raise ValueError("Usuário é obrigatório.")
    if len(username) > 128:
        raise ValueError("Usuário deve ter no máximo 128 caracteres.")
    if len(password) < 8:
        raise ValueError("Senha deve ter pelo menos 8 caracteres.")
    requirements = (
        re.search(r"[a-z]", password), re.search(r"[A-Z]", password),
        re.search(r"\d", password), re.search(r"[^A-Za-z0-9]", password),
    )
    if not all(requirements):
        raise ValueError("Senha deve conter letra minúscula, maiúscula, número e caractere especial.")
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
                SELECT id, username, password_hash, active, created_at,
                       failed_attempts, locked_until
                FROM app_users
                WHERE username = %s
            """, (username.strip(),))
            row = cur.fetchone()
            if not row or not row[3]:
                return None
            now = datetime.now(timezone.utc)
            if row[6] and row[6] > now:
                return None
            if not verify_password(password, row[2]):
                failed_attempts = int(row[5] or 0) + 1
                locked_until = now + timedelta(minutes=15) if failed_attempts >= 5 else None
                cur.execute("""
                    UPDATE app_users SET failed_attempts = %s, locked_until = %s
                    WHERE id = %s
                """, (failed_attempts, locked_until, row[0]))
                return None
            replacement_hash = hash_password(password) if password_needs_rehash(row[2]) else row[2]
            cur.execute("""
                UPDATE app_users
                SET failed_attempts = 0, locked_until = NULL, password_hash = %s
                WHERE id = %s
            """, (replacement_hash, row[0]))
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


def purge_expired_tokens() -> None:
    """Remove tokens expirados; pode ser chamada por um agendador externo."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM revoked_tokens WHERE expires_at <= NOW()")
            cur.execute("DELETE FROM refresh_tokens WHERE expires_at <= NOW()")


def _maybe_purge_expired_tokens() -> None:
    """Limita a limpeza oportunista a uma execução por hora por processo."""
    global _last_cleanup
    now = time.monotonic()
    if now - _last_cleanup < 3600:
        return
    with _cleanup_lock:
        if now - _last_cleanup < 3600:
            return
        purge_expired_tokens()
        _last_cleanup = now


def revoke_token(jti: str, expires_at: datetime) -> None:
    _maybe_purge_expired_tokens()
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO revoked_tokens (jti, expires_at, revoked_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (jti) DO NOTHING
            """, (jti, expires_at, datetime.now(timezone.utc)))


def token_is_revoked(jti: str) -> bool:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM revoked_tokens WHERE jti = %s AND expires_at > NOW()", (jti,))
            return cur.fetchone() is not None


def store_refresh_token(username: str, token_hash: str, expires_at: datetime) -> None:
    _maybe_purge_expired_tokens()
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO refresh_tokens
                    (token_hash, user_id, family_id, created_at, expires_at)
                SELECT %s, id, %s, %s, %s FROM app_users
                WHERE username = %s AND active = TRUE
            """, (token_hash, str(uuid.uuid4()), datetime.now(timezone.utc), expires_at, username))
            if cur.rowcount != 1:
                raise ValueError("Usuário inativo ou inexistente.")


def rotate_refresh_token(old_hash: str, new_hash: str, expires_at: datetime) -> str | None:
    """Consome um refresh token e cria seu sucessor na mesma transação."""
    now = datetime.now(timezone.utc)
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT rt.user_id, rt.family_id, rt.expires_at, rt.revoked_at, u.username, u.active
                FROM refresh_tokens rt JOIN app_users u ON u.id = rt.user_id
                WHERE rt.token_hash = %s FOR UPDATE
            """, (old_hash,))
            row = cur.fetchone()
            if not row:
                return None
            if row[3] is not None:
                # Reutilização de um token rotacionado: invalida toda a família.
                cur.execute("""
                    UPDATE refresh_tokens SET revoked_at = COALESCE(revoked_at, %s)
                    WHERE family_id = %s
                """, (now, row[1]))
                return None
            if row[2] <= now or not row[5]:
                cur.execute("UPDATE refresh_tokens SET revoked_at = %s WHERE token_hash = %s", (now, old_hash))
                return None
            cur.execute("""
                UPDATE refresh_tokens SET revoked_at = %s, replaced_by_hash = %s
                WHERE token_hash = %s
            """, (now, new_hash, old_hash))
            cur.execute("""
                INSERT INTO refresh_tokens
                    (token_hash, user_id, family_id, created_at, expires_at)
                VALUES (%s, %s, %s, %s, %s)
            """, (new_hash, row[0], row[1], now, expires_at))
            return str(row[4])


def revoke_refresh_token(token_hash: str) -> None:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE refresh_tokens SET revoked_at = COALESCE(revoked_at, %s)
                WHERE token_hash = %s
            """, (datetime.now(timezone.utc), token_hash))
