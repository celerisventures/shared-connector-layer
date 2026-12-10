"""How exceptions become the shared reply envelope."""

from __future__ import annotations

import logging
import traceback

from flask import Flask
from werkzeug.exceptions import HTTPException

from connector_service.api.responses.envelope import failed
from connector_service.core.errors import ConnectorError

log = logging.getLogger("connector_service")


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ConnectorError)
    def connector_error(error: ConnectorError):
        return failed(
            error.code,
            error.message,
            error.retryable,
            error.status,
            retry_after_seconds=error.retry_after_seconds,
        )

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException):
        if error.code is None or error.code < 400:
            return error  # redirects pass through
        if error.code == 404:
            return failed("NOT_FOUND", "Not found", False, 404)
        if error.code >= 500:
            return failed("INTERNAL_ERROR", "Something went wrong", False, error.code)
        return failed("INVALID_INPUT", "The request was not accepted", False, error.code)

    @app.errorhandler(Exception)
    def unexpected_error(error: Exception):
        # Only the type and the places: the message may hold a token or a vendor body.
        where = " <- ".join(
            f"{frame.filename}:{frame.lineno} {frame.name}"
            for frame in reversed(traceback.extract_tb(error.__traceback__))
        )
        log.error("Unexpected %s at %s", type(error).__name__, where)
        return failed("INTERNAL_ERROR", "Something went wrong", False, 500)
