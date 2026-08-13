"""Stable public errors and exception handlers for the API."""

from __future__ import annotations

from collections.abc import Sequence

import duckdb
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api.schemas import ErrorBody, ErrorDetail, ErrorEnvelope


class APIError(Exception):
    """An expected failure safe to translate into a public error."""

    status_code = 500
    code = "internal_error"
    public_message = "The request could not be completed."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: Sequence[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(message or self.public_message)
        self.message = message or self.public_message
        self.details = list(details) if details else None


class ResourceNotFound(APIError):
    status_code = 404
    code = "not_found"
    public_message = "The requested resource was not found."


class InvalidFilter(APIError):
    status_code = 422
    code = "invalid_filter"
    public_message = "One or more filters are invalid."


class SnapshotUnavailable(APIError):
    status_code = 503
    code = "snapshot_unavailable"
    public_message = "The analytics snapshot is unavailable."


class SnapshotIncompatible(APIError):
    status_code = 503
    code = "snapshot_incompatible"
    public_message = "The analytics snapshot is incompatible with this API."


def _response(error: ErrorBody, status_code: int) -> JSONResponse:
    envelope = ErrorEnvelope(error=error)
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers without exposing paths, SQL, or stack traces."""

    @app.exception_handler(APIError)
    async def api_error_handler(_request: Request, error: APIError) -> JSONResponse:
        return _response(
            ErrorBody(code=error.code, message=error.message, details=error.details),
            error.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, error: RequestValidationError
    ) -> JSONResponse:
        details = []
        for item in error.errors():
            location = ".".join(str(part) for part in item.get("loc", ()) if part != "query")
            details.append(
                ErrorDetail(field=location or None, reason=str(item.get("msg", "invalid")))
            )
        return _response(
            ErrorBody(
                code="validation_error",
                message="The request parameters are invalid.",
                details=details,
            ),
            422,
        )

    @app.exception_handler(duckdb.Error)
    async def database_error_handler(_request: Request, _error: duckdb.Error) -> JSONResponse:
        return _response(
            ErrorBody(code="query_failed", message="The analytics query could not be completed."),
            500,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_request: Request, _error: Exception) -> JSONResponse:
        return _response(
            ErrorBody(code="internal_error", message="The request could not be completed."),
            500,
        )


def filter_detail(field: str, reason: str) -> list[ErrorDetail]:
    return [ErrorDetail(field=field, reason=reason)]
