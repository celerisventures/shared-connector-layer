"""ERP domain product routes (future).

Shared connection lifecycle and run-action shell live in ``api.routes``.
Keep separate from ``api.crm`` until ERP connectors need their own surface.
"""

from __future__ import annotations

from flask import Blueprint


def erp_blueprint() -> Blueprint:
    return Blueprint("erp", __name__, url_prefix="/v1/erp")
