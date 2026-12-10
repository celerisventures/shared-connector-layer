"""Which product is calling. The product checks its own users."""

from __future__ import annotations

import hashlib
import hmac

from flask import Request

from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError


def authenticate(request: Request, settings: Settings) -> str:
    """The product id whose secret was sent. Every hash is compared."""
    kind, _, secret = request.headers.get("Authorization", "").partition(" ")
    given = hashlib.sha256(secret.strip().encode()).hexdigest()
    matched = ""
    for product_id, digest in settings.products:
        if hmac.compare_digest(given, digest):
            matched = product_id
    if kind != "Bearer" or not matched:
        raise ConnectorError("UNAUTHORIZED", "Missing or wrong product secret")
    return matched


def read_scope(request: Request, settings: Settings) -> Scope:
    return Scope(authenticate(request, settings))
