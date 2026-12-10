"""The one reply shape products and admin callers get back."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date
from typing import Any

from flask import jsonify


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
