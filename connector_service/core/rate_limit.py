"""Parse vendor Retry-After and build RATE_LIMITED errors (B10)."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from connector_service.core.errors import ConnectorError

MAX_RETRY_AFTER_SECONDS = 3600


def parse_retry_after(
    response: httpx.Response | None,
    *,
    now: datetime | None = None,
) -> int | None:
    """Seconds to wait from Retry-After (integer or HTTP-date). None if missing/invalid."""
    if response is None:
        return None
    raw = response.headers.get("Retry-After") or response.headers.get("retry-after")
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    if value.isdigit():
        return min(MAX_RETRY_AFTER_SECONDS, max(0, int(value)))
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    clock = now or datetime.now(timezone.utc)
    seconds = int((when - clock).total_seconds())
    if seconds < 0:
        return 0
    return min(MAX_RETRY_AFTER_SECONDS, seconds)


def rate_limited(
    message: str,
    response: httpx.Response | None = None,
    *,
    now: datetime | None = None,
) -> ConnectorError:
    return ConnectorError(
        "RATE_LIMITED",
        message,
        retry_after_seconds=parse_retry_after(response, now=now),
    )
