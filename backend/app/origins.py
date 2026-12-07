"""Browser origins allowed to use the API, which has no authentication of its own."""

from __future__ import annotations

import os
from collections.abc import Collection

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def allowed_origins_from_env() -> list[str]:
    """Comma-separated VIGILO_CORS_ORIGINS, default: the local frontend."""
    raw = os.environ.get("VIGILO_CORS_ORIGINS", "").strip() or DEFAULT_ORIGINS
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


class OriginGuard:
    """Refuses HTTP and WebSocket requests that a browser sends from a foreign page.

    CORS headers only stop the page from reading the response: a plain POST is still
    executed, and WebSockets are not covered at all. Clients that are not browsers
    (curl, scripts) send no Origin header and are let through.
    """

    def __init__(self, app: ASGIApp, allowed: Collection[str]) -> None:
        self._app = app
        self._allowed = frozenset(allowed)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            origin = Headers(scope=scope).get("origin")
            if origin is not None and origin not in self._allowed:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await PlainTextResponse("origin not allowed", status_code=403)(scope, receive, send)
                return
        await self._app(scope, receive, send)
