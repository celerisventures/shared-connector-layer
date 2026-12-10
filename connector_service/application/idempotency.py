"""Idempotency-Key handling for write actions (plan 3.4)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from connector_service.api.responses import _plain
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService

MAX_KEY_LENGTH = 256


def fingerprint(payload: dict) -> str:
    """Stable hash of the request body. Same body → same fingerprint."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def require_key(raw: str | None) -> str:
    if raw is None or not isinstance(raw, str) or not raw.strip():
        raise ConnectorError("INVALID_INPUT", "Idempotency-Key header is required for this action")
    key = raw.strip()
    if len(key) > MAX_KEY_LENGTH:
        raise ConnectorError("INVALID_INPUT", "Idempotency-Key is too long")
    return key


def as_result(value: Any) -> dict:
    plain = _plain(value)
    if not isinstance(plain, dict):
        raise ConnectorError("INTERNAL_ERROR", "Write actions must return an object result")
    return plain


async def remember(
    store: MetadataStoreService,
    connection_id: str,
    action: str,
    key: str,
    status: str,
    result: dict | None,
) -> None:
    await store.finish_idempotency(connection_id, action, key, status, result)
