"""Paging for the fake adapters: the page token is simply the next position."""

from __future__ import annotations

from connector_service.core.errors import ConnectorError


def page(items: list, token: str | None, limit: int) -> tuple[list, str | None]:
    if token is not None and not (token.isascii() and token.isdigit()):
        raise ConnectorError("INVALID_INPUT", "Unknown page token")
    start = int(token or 0)
    end = start + limit
    return items[start:end], str(end) if end < len(items) else None
