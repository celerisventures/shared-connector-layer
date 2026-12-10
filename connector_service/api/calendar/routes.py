"""Calendar domain product routes.

Shared connection lifecycle and run-action shell live in ``api.routes``.
Domain-specific endpoints beyond that shell land here.
"""

from __future__ import annotations

from flask import Blueprint


def calendar_blueprint() -> Blueprint:
    return Blueprint("calendar", __name__, url_prefix="/v1/calendar")
