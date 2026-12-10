"""Hardening headers on every API response.

Written as plain ASGI rather than ``BaseHTTPMiddleware`` on purpose: the
roll-slip PDFs and the other file downloads stream their bytes, and the
BaseHTTP middleware would buffer them just to rewrite the header block.
"""

from __future__ import annotations

from typing import Any

from starlette.datastructures import MutableHeaders

# Sent on every response. `nosniff` is the important one for an API that
# serves both JSON and files: without it a browser may honour a wrong
# Content-Type and run an uploaded file as a script.
STATIC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    # The API returns no HTML of its own, so nothing legitimate frames it.
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "X-Permitted-Cross-Domain-Policies": "none",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}

# Only meaningful over TLS - a browser ignores HSTS on plain HTTP, and
# sending it there would be harmless but misleading.
HSTS = "Strict-Transport-Security: max-age=31536000; includeSubDomains"


class SecurityHeadersMiddleware:
    """Adds `headers` to any HTTP response that does not already set them."""

    def __init__(self, app: Any, headers: dict[str, str] | None = None) -> None:
        self.app = app
        self.headers = dict(headers) if headers is not None else dict(STATIC_HEADERS)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Any) -> None:
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                for key, value in self.headers.items():
                    if key.lower() not in out:
                        out[key] = value
                if scope.get("scheme") == "https" and "strict-transport-security" not in out:
                    out["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            await send(message)

        await self.app(scope, receive, send_wrapper)
