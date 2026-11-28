"""Consistent error responses that never expose stack traces, secrets or submitted values.

Every error body has the shape:
    {"error": {"code": str, "message": str, "request_id": str, "details"?: list}}
"""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("app.errors")

_STATUS_CODES = {
    400: "bad_request",
    401: "not_authenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def error_response(
    request: Request,
    status_code: int,
    message: str,
    details: list | None = None,
    code: str | None = None,
) -> JSONResponse:
    body = {
        "code": code or _STATUS_CODES.get(status_code, "error"),
        "message": message,
        "request_id": getattr(request.state, "request_id", "-"),
    }
    if details:
        body["details"] = details
    return JSONResponse(status_code=status_code, content={"error": body})


def api_error(
    status_code: int, message: str, code: str | None = None, details: list | None = None
) -> HTTPException:
    """HTTPException with an optional machine-readable code and details list, e.g.
    raise api_error(409, "Possible duplicate patient.", "possible_duplicate", [...])."""
    return HTTPException(
        status_code=status_code,
        detail={"message": message, "code": code, "details": details or []},
    )


async def _http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict):
        return error_response(
            request,
            exc.status_code,
            exc.detail.get("message", "Request failed."),
            exc.detail.get("details") or None,
            exc.detail.get("code"),
        )
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return error_response(request, exc.status_code, message)


async def _validation_exception(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Report where and why validation failed, but not the submitted value: it may be patient data.
    details = [
        {"field": ".".join(str(part) for part in err.get("loc", ())), "message": err.get("msg")}
        for err in exc.errors()
    ]
    return error_response(request, 422, "Some fields are missing or invalid.", details)


async def _unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return error_response(
        request, 500, "Something went wrong on our side. Please try again or ask staff for help."
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation_exception)
    app.add_exception_handler(Exception, _unhandled_exception)
