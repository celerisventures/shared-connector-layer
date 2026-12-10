"""Chat domain product routes.

Shared connection lifecycle and run-action shell live in ``api.routes``.
Domain-specific endpoints beyond that shell land here.
"""

from __future__ import annotations

from flask import Blueprint


def chat_blueprint() -> Blueprint:
    return Blueprint("chat", __name__, url_prefix="/v1/chat")
