"""B10: parse Retry-After and surface it on RATE_LIMITED."""

from datetime import datetime, timedelta, timezone

import httpx

from connector_service.core.rate_limit import MAX_RETRY_AFTER_SECONDS, parse_retry_after, rate_limited


def _response(header_value: str | None) -> httpx.Response:
    headers = {}
    if header_value is not None:
        headers["Retry-After"] = header_value
    return httpx.Response(429, headers=headers)


def test_parse_retry_after_seconds():
    assert parse_retry_after(_response("3")) == 3
    assert parse_retry_after(_response("0")) == 0


def test_parse_retry_after_http_date():
    now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    when = now + timedelta(seconds=45)
    header = when.strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert parse_retry_after(_response(header), now=now) == 45


def test_parse_retry_after_missing_or_bad():
    assert parse_retry_after(None) is None
    assert parse_retry_after(_response(None)) is None
    assert parse_retry_after(_response("")) is None
    assert parse_retry_after(_response("not-a-date")) is None


def test_parse_retry_after_caps():
    assert parse_retry_after(_response(str(MAX_RETRY_AFTER_SECONDS + 100))) == MAX_RETRY_AFTER_SECONDS


def test_rate_limited_carries_seconds():
    error = rate_limited("slow down", _response("12"))
    assert error.code == "RATE_LIMITED"
    assert error.retry_after_seconds == 12
    assert error.retryable is True
