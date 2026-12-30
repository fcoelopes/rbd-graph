"""Persistent request deduplication for authenticated system mutations."""

import hashlib
import logging
import re

from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from rbd import db_auth

logger = logging.getLogger(__name__)
_KEY_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class _ResponseTooLarge(Exception):
    pass


class IdempotencyMiddleware:
    def __init__(self, app, max_response_bytes: int):
        self.app = app
        self.max_response_bytes = max_response_bytes

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if (scope["type"] != "http" or scope.get("method") not in _MUTATING_METHODS
                or not (path == "/systems" or path.startswith("/systems/"))
                or not scope.get("state", {}).get("auth_subject")):
            await self.app(scope, receive, send)
            return

        async def error(status: int, detail: str, headers: dict | None = None):
            await JSONResponse(status_code=status, content={"detail": detail}, headers=headers)(scope, receive, send)

        keys = [value for name, value in scope.get("headers", []) if name.lower() == b"idempotency-key"]
        if not keys:
            await error(428, "Idempotency-Key é obrigatório para alterar sistemas.")
            return
        if len(keys) != 1:
            await error(400, "Idempotency-Key inválido.")
            return
        try:
            request_key = keys[0].decode("ascii")
        except UnicodeDecodeError:
            await error(400, "Idempotency-Key inválido.")
            return
        if not _KEY_PATTERN.fullmatch(request_key):
            await error(400, "Idempotency-Key inválido.")
            return

        headers = {name.lower(): value for name, value in scope.get("headers", [])}
        digest = hashlib.sha256()
        for part in (
            scope["method"].encode(), scope.get("raw_path", path.encode()),
            scope.get("query_string", b""), headers.get(b"content-type", b""),
            scope["state"]["_limited_request_body"],
        ):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
        request_hash = digest.hexdigest()
        subject = scope["state"]["auth_subject"]
        state, stored = await run_in_threadpool(
            db_auth.reserve_idempotency, subject, request_key, request_hash,
        )
        if state == "conflict":
            await error(409, "Idempotency-Key já foi usado em outra requisição.")
            return
        if state == "pending":
            await error(409, "Requisição com esta chave ainda está em andamento.", {"Retry-After": "1"})
            return
        if state == "replay":
            response_headers = {"Idempotency-Replayed": "true"}
            if stored["content_type"]:
                response_headers["Content-Type"] = stored["content_type"]
            await Response(content=stored["body"], status_code=stored["status"], headers=response_headers)(
                scope, receive, send,
            )
            return

        messages = []
        response_size = 0

        async def capture(message):
            nonlocal response_size
            if message["type"] == "http.response.body":
                response_size += len(message.get("body", b""))
                if response_size > self.max_response_bytes:
                    raise _ResponseTooLarge
            messages.append(message)

        try:
            await self.app(scope, receive, capture)
        except _ResponseTooLarge:
            logger.error("Resposta de mutação excedeu o limite de idempotência")
            await error(500, "Resultado da operação precisa de verificação antes de tentar novamente.")
            return

        start = next(message for message in messages if message["type"] == "http.response.start")
        status = start["status"]
        if status < 500:
            response_headers = {name.lower(): value for name, value in start.get("headers", [])}
            body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
            try:
                await run_in_threadpool(
                    db_auth.complete_idempotency, subject, request_key, request_hash,
                    status, body, response_headers.get(b"content-type", b"").decode("latin-1") or None,
                )
            except Exception:
                logger.exception("Falha ao finalizar reserva de idempotência")
                await error(503, "Resultado da operação precisa de verificação antes de tentar novamente.")
                return
        for message in messages:
            await send(message)
