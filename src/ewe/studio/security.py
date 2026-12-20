"""Local-first HTTP security middleware for EWE Studio."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

_ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]", "testserver"})
_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
SESSION_COOKIE_NAME = "ewe_studio_session"
_UNAUTHENTICATED_API_PATHS = frozenset(
    {"/api/health", "/api/auth/status", "/api/auth/session", "/api/auth/logout"}
)


def extract_provided_token(request: Request) -> str | None:
    """Extract session token from headers or HttpOnly session cookie (never URL query)."""
    provided = request.headers.get("x-ewe-token")
    if not provided:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    if not provided:
        provided = request.cookies.get(SESSION_COOKIE_NAME)
    return provided or None


def is_authenticated_request(request: Request, session_token: str) -> bool:
    """Constant-time verification of request session credentials."""
    provided = extract_provided_token(request)
    if not provided:
        return False
    return hmac.compare_digest(provided, session_token)


def generate_session_token() -> str:
    """Generate a cryptographically random per-session token."""
    return secrets.token_urlsafe(32)


def _extract_host_only(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[: end + 1] if end != -1 else host
    if ":" in host:
        return host.split(":", 1)[0]
    return host


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in ("127.0.0.1", "localhost", "::1")


class StudioSecurityMiddleware(BaseHTTPMiddleware):
    """Enforces loopback Host/Origin checks, request size bounds, and session token auth."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        session_token: str,
        max_request_bytes: int = 4_194_304,
    ) -> None:
        super().__init__(app)
        self._session_token = session_token
        self._max_request_bytes = max_request_bytes

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        # 1. Host header validation
        host_header = request.headers.get("host", "")
        if host_header and _extract_host_only(host_header) not in _ALLOWED_LOOPBACK_HOSTS:
            return JSONResponse(
                status_code=403,
                content={"error": "FORBIDDEN_HOST", "message": "Non-loopback Host rejected."},
            )

        # 2. Request size bound
        content_len = request.headers.get("content-length")
        if content_len is not None:
            try:
                if int(content_len) > self._max_request_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": "PAYLOAD_TOO_LARGE",
                            "message": f"Request exceeds max_request_bytes={self._max_request_bytes}.",
                        },
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"error": "INVALID_HEADER", "message": "Invalid Content-Length."},
                )

        # 3. Origin validation on state-changing requests (loopback + same-host:port when Host is set)
        if request.method in _STATE_CHANGING_METHODS:
            origin = request.headers.get("origin")
            if origin is not None:
                if not _is_loopback_origin(origin):
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error": "FORBIDDEN_ORIGIN",
                            "message": "Cross-origin state-changing request rejected.",
                        },
                    )
                if host_header:
                    origin_netloc = urlparse(origin).netloc.lower()
                    if origin_netloc != host_header.strip().lower():
                        return JSONResponse(
                            status_code=403,
                            content={
                                "error": "FORBIDDEN_ORIGIN",
                                "message": "Cross-port state-changing request rejected.",
                            },
                        )

        # 4. Token / HttpOnly session cookie auth for /api/* (excluding auth & health endpoints)
        path = request.url.path
        if (
            path.startswith("/api/")
            and path not in _UNAUTHENTICATED_API_PATHS
            and not is_authenticated_request(request, self._session_token)
        ):
            return JSONResponse(
                status_code=401,
                content={
                    "error": "UNAUTHORIZED",
                    "message": "Missing or invalid session token.",
                },
            )

        return await call_next(request)
