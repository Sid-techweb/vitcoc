"""Security middleware: request-body size cap and response headers.

Pure ASGI (no extra dependency). The size cap runs before any route reads the body, so an oversized upload is
refused with 413 instead of being buffered in memory first.
"""
from __future__ import annotations

import json

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # multipart image uploads (routes enforce their own, tighter, image limit)
MAX_JSON_BYTES = 2 * 1024 * 1024  # every other request body

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'"
)
HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")  # Swagger UI loads assets from a CDN, so no CSP there


def _limit_for(headers: dict[bytes, bytes]) -> int:
    ctype = headers.get(b"content-type", b"").lower()
    return MAX_UPLOAD_BYTES if ctype.startswith(b"multipart/") else MAX_JSON_BYTES


async def _reject(send, status: int, message: str) -> None:
    body = json.dumps({"detail": message}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        limit = _limit_for(headers)
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                too_big = int(declared) > limit
            except ValueError:
                await _reject(send, 400, "Invalid Content-Length.")
                return
            if too_big:
                await _reject(send, 413, "Request body is too large.")
                return

        received = 0
        exceeded = False

        async def limited_receive():
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    return {"type": "http.disconnect"}  # stop the app reading; we answer 413 below
            return message

        path = scope.get("path", "")
        extra = list(HEADERS)
        if not path.startswith(DOC_PATHS):
            extra.append((b"content-security-policy", CSP.encode()))
        started = False

        async def send_with_headers(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if exceeded:
                    message = {**message, "status": 413}
                message = {**message, "headers": list(message.get("headers", [])) + extra}
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except Exception:
            if exceeded and not started:
                await _reject(send, 413, "Request body is too large.")
                return
            raise
