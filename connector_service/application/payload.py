"""Reading typed values out of an action's payload."""

from __future__ import annotations

from datetime import datetime, timezone

from connector_service.core.errors import ConnectorError

MAX_LIMIT = 1000


def _invalid(message: str) -> ConnectorError:
    return ConnectorError("INVALID_INPUT", message)


def text(payload: dict, name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{name} must be a non-empty string")
    return value


def optional_text(payload: dict, name: str) -> str | None:
    return None if payload.get(name) is None else text(payload, name)


def limit(payload: dict, default: int) -> int:
    value = payload.get("limit", default)
    if type(value) is not int or not 1 <= value <= MAX_LIMIT:
        raise _invalid(f"limit must be a whole number from 1 to {MAX_LIMIT}")
    return value


def optional_time(payload: dict, name: str) -> datetime | None:
    """ISO 8601. A time with no offset is taken as UTC."""
    value = optional_text(payload, name)
    if value is None:
        return None
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        raise _invalid(f"{name} must be an ISO 8601 date or time") from None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def addresses(payload: dict, name: str) -> list[str]:
    value = payload.get(name)
    if not isinstance(value, list) or not value:
        raise _invalid(f"{name} must be a non-empty list of addresses")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise _invalid(f"{name} must be a non-empty list of addresses")
        out.append(item.strip())
    return out


def optional_addresses(payload: dict, name: str) -> list[str]:
    if payload.get(name) is None:
        return []
    return addresses(payload, name)


def optional_html(payload: dict) -> str | None:
    value = payload.get("html")
    if value is None:
        return None
    if not isinstance(value, str):
        raise _invalid("html must be a string")
    return value


def flag(payload: dict, name: str, default: bool = False) -> bool:
    if name not in payload or payload[name] is None:
        return default
    value = payload[name]
    if type(value) is not bool:
        raise _invalid(f"{name} must be true or false")
    return value


def optional_bool(payload: dict, name: str) -> bool | None:
    if name not in payload or payload[name] is None:
        return None
    value = payload[name]
    if type(value) is not bool:
        raise _invalid(f"{name} must be true or false")
    return value
