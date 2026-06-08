"""auth.py — utilitários de senha e JWT sem dependências externas."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210_000)
    return "pbkdf2_sha256$210000$" + base64.urlsafe_b64encode(salt).decode() + "$" + base64.urlsafe_b64encode(digest).decode()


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


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def _jwt_secret() -> bytes:
    secret = os.getenv("JWT_SECRET") or os.getenv("RBD_JWT_SECRET") or "dev-only-change-me"
    return secret.encode("utf-8")


def create_access_token(subject: str, expires_minutes: int | None = None) -> str:
    ttl = int(expires_minutes or os.getenv("JWT_EXPIRES_MINUTES", "480"))
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": subject, "iat": now, "exp": now + ttl * 60}
    signing_input = ".".join([
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8")),
        _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
    ])
    signature = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return signing_input + "." + _b64url(signature)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        header_s, payload_s, signature_s = token.split(".", 2)
        signing_input = f"{header_s}.{payload_s}"
        expected = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
        actual = _b64url_decode(signature_s)
        if not hmac.compare_digest(actual, expected):
            raise ValueError("Assinatura JWT inválida.")
        payload = json.loads(_b64url_decode(payload_s))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("JWT expirado.")
        if not payload.get("sub"):
            raise ValueError("JWT sem subject.")
        return payload
    except Exception as exc:
        raise ValueError("Token inválido.") from exc
