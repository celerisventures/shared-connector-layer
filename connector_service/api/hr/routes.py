"""HR domain product routes (future).

Shared connection lifecycle and run-action shell live in ``api.routes``.
"""

from __future__ import annotations

from flask import Blueprint


def hr_blueprint() -> Blueprint:
    return Blueprint("hr", __name__, url_prefix="/v1/hr")
