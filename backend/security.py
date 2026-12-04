"""Security middleware: request-body size cap and response headers.

Pure ASGI (no extra dependency). The size cap runs before any route reads the body, so an oversized upload is
refused with 413 instead of being buffered in memory first.
"""
from __future__ import annotations

from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse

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


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        extra = list(HEADERS)
        if path not in DOC_PATHS:
            extra.append((b"content-security-policy", CSP.encode()))

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        async def reject(status, detail):
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send_with_headers)

        raw_headers = scope.get("headers", [])
        headers = dict(raw_headers)
        if scope["method"] not in {"GET", "HEAD", "OPTIONS"} and headers.get(b"sec-fetch-site") == b"cross-site":
            await reject(403, "Cross-site browser writes are not allowed.")
            return

        limit = _limit_for(headers)
        lengths = [value for name, value in raw_headers if name == b"content-length"]
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit():
                await reject(400, "Invalid Content-Length.")
                return
            # Compare decimal strings so even a very long declared size needs no integer conversion.
            size = lengths[0].lstrip(b"0")
            ceiling = str(limit).encode()
            if (len(size), size) > (len(ceiling), ceiling):
                await reject(413, "Request body is too large.")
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
                    # The multipart parser closes its open temporary files on this exception.
                    raise MultiPartException("Request body is too large.")
            return message

        async def send_result(message):
            if exceeded:
                if message["type"] == "http.response.start":
                    await reject(413, "Request body is too large.")
                return
            await send_with_headers(message)

        try:
            await self.app(scope, limited_receive, send_result)
        except MultiPartException:
            if not exceeded:
                raise
            await reject(413, "Request body is too large.")
