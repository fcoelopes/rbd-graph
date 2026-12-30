"""Limit HTTP request bodies before FastAPI parses them into memory."""

from fastapi.responses import JSONResponse


class RequestBodyLimitMiddleware:
    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def reject():
            response = JSONResponse(
                status_code=413,
                content={"detail": "Corpo da requisição excede o limite permitido."},
                headers={"Connection": "close"} if scope.get("http_version") != "2" else None,
            )
            await response(scope, receive, send)

        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    if int(value) > self.max_bytes:
                        await reject()
                        return
                except ValueError:
                    pass  # A contagem real abaixo continua protegendo o corpo.

        buffered = bytearray()
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.max_bytes:
                await reject()
                return
            buffered.extend(chunk)
            if not message.get("more_body", False):
                break

        body = bytes(buffered)
        scope.setdefault("state", {})["_limited_request_body"] = body
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
