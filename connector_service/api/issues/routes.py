"""Issue tracker product routes.

Shared connection lifecycle and run-action shell live in ``api.routes``.
"""

from __future__ import annotations

from flask import Blueprint


def issues_blueprint() -> Blueprint:
    return Blueprint("issues", __name__, url_prefix="/v1/issues")
