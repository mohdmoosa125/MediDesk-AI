"""Request ID and security-header middleware."""

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import request_id_var

logger = logging.getLogger("app.request")

# Accept a caller-supplied request ID only if it is short and harmless to log.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "medidesk"
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class CsrfHeaderMiddleware(BaseHTTPMiddleware):
    """Unsafe API requests must carry `X-Requested-With: medidesk`.

    Browsers cannot add custom headers to cross-site form posts, and a cross-origin
    fetch with this header needs a CORS preflight that only allowed origins pass.
    Together with SameSite=Strict cookies this blocks CSRF.
    """

    def __init__(self, app, api_prefix: str) -> None:
        super().__init__(app)
        self.api_prefix = api_prefix

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if (
            request.method in _UNSAFE_METHODS
            and request.url.path.startswith(self.api_prefix)
            and request.headers.get(CSRF_HEADER) != CSRF_VALUE
        ):
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "forbidden",
                        "message": "Request blocked: missing security header.",
                        "request_id": getattr(request.state, "request_id", "-"),
                    }
                },
            )
        return await call_next(request)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _SAFE_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)

        # Path only, never the query string: queries could one day carry search terms.
        logger.info(
            "%s %s -> %s (%.0f ms)",
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
            extra={"request_id": request_id},
        )
        response.headers["X-Request-ID"] = request_id
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response
