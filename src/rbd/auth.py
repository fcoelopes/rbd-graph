"""auth.py — utilitários de senha e JWT sem dependências externas."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
import warnings
from typing import Any


PBKDF2_ITERATIONS = 600_000
_development_secret: bytes | None = None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    salt_encoded = base64.urlsafe_b64encode(salt).decode()
    digest_encoded = base64.urlsafe_b64encode(digest).decode()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_encoded}${digest_encoded}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations_s, salt_s, digest_s = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_s.encode())
        expected = base64.urlsafe_b64decode(digest_s.encode())
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations_s))
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def password_needs_rehash(encoded: str) -> bool:
    try:
        algorithm, iterations_s, *_ = encoded.split("$", 3)
        return algorithm != "pbkdf2_sha256" or int(iterations_s) < PBKDF2_ITERATIONS
    except (TypeError, ValueError):
        return True


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def _jwt_secret() -> bytes:
    global _development_secret
    secret = os.getenv("JWT_SECRET") or os.getenv("RBD_JWT_SECRET")
    if secret:
        if len(secret.encode("utf-8")) < 32:
            raise RuntimeError("JWT_SECRET deve ter pelo menos 32 bytes.")
        return secret.encode("utf-8")
    if os.getenv("AUTH_REQUIRED", "false").lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("JWT_SECRET é obrigatório quando AUTH_REQUIRED=true.")
    if _development_secret is None:
        _development_secret = secrets.token_bytes(32)
        warnings.warn("JWT_SECRET ausente; usando chave aleatória apenas para desenvolvimento.", RuntimeWarning)
    return _development_secret


def validate_auth_config() -> None:
    _jwt_secret()


def create_access_token(subject: str, expires_minutes: int | None = None) -> str:
    ttl = int(expires_minutes or os.getenv("JWT_EXPIRES_MINUTES", "60"))
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": subject, "iat": now, "exp": now + ttl * 60, "jti": str(uuid.uuid4())}
    signing_input = ".".join([
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8")),
        _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
    ])
    signature = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return signing_input + "." + _b64url(signature)


def create_refresh_token() -> str:
    """Cria um token opaco; somente o hash deve ser persistido."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def refresh_token_ttl_days() -> int:
    return int(os.getenv("REFRESH_TOKEN_EXPIRES_DAYS", "30"))


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        header_s, payload_s, signature_s = token.split(".", 2)
        signing_input = f"{header_s}.{payload_s}"
        expected = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
        actual = _b64url_decode(signature_s)
        if not hmac.compare_digest(actual, expected):
            raise ValueError("Assinatura JWT inválida.")
        header = json.loads(_b64url_decode(header_s))
        if header.get("alg") != "HS256" or header.get("typ") != "JWT":
            raise ValueError("Cabeçalho JWT inválido.")
        payload = json.loads(_b64url_decode(payload_s))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("JWT expirado.")
        if not payload.get("sub"):
            raise ValueError("JWT sem subject.")
        return payload
    except Exception as exc:
        raise ValueError("Token inválido.") from exc
