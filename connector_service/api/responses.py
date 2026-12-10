"""The one reply shape, and how errors become it."""

from __future__ import annotations

import logging
import traceback
from dataclasses import asdict, is_dataclass
from datetime import date
from typing import Any

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from connector_service.core.errors import ConnectorError

log = logging.getLogger("connector_service")


def _plain(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, date):  # datetime is a date
        return value.isoformat()
    return value


def ok(data: Any):
    return jsonify({"ok": True, "data": _plain(data)})


def failed(
    code: str,
    message: str,
    retryable: bool,
    status: int,
    *,
    retry_after_seconds: int | None = None,
):
    error = {"code": code, "message": message, "retryable": retryable}
    response = jsonify({"ok": False, "error": error})
    if retry_after_seconds is not None and status == 429:
        response.headers["Retry-After"] = str(retry_after_seconds)
    return response, status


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
