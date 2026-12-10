"""Files domain product routes.

Shared connection lifecycle and run-action shell live in ``api.routes``.
Domain-specific endpoints beyond that shell land here.
"""

from __future__ import annotations

from flask import Blueprint


def files_blueprint() -> Blueprint:
    return Blueprint("files", __name__, url_prefix="/v1/files")
