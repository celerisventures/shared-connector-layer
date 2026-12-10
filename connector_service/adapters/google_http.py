"""Shared Google REST helpers for Calendar and Drive. Never log response bodies."""

from __future__ import annotations

import httpx

from connector_service.core.errors import ConnectorError
from connector_service.core.rate_limit import rate_limited

TIMEOUT_SECONDS = 20


async def call_google(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str,
    params: dict | None = None,
    json_body: dict | None = None,
    content: bytes | None = None,
    headers: dict | None = None,
    writes: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.Response:
    req_headers = {"Authorization": f"Bearer {token}", **(headers or {})}
    try:
        async with httpx.AsyncClient(
            base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport
        ) as client:
            return await client.request(
                method,
                path,
                params=params,
                json=json_body,
                content=content,
                headers=req_headers,
            )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Google", retryable=True) from None
    except httpx.HTTPError:
        if writes:
            raise ConnectorError(
                "OUTCOME_UNKNOWN",
                "Google did not answer. Check before trying again",
            ) from None
        raise ConnectorError("PROVIDER_ERROR", "Google did not answer", retryable=True) from None


def raise_for_google(response: httpx.Response, *, writes: bool = False, not_found: str = "Not found") -> None:
    if response.status_code in (200, 201, 204):
        return
    if response.status_code == 401:
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Google")
    if response.status_code == 403:
        raise ConnectorError("FORBIDDEN", "Google refused this action")
    if response.status_code == 404:
        raise ConnectorError("NOT_FOUND", not_found)
    if response.status_code == 429:
        raise rate_limited("Google is limiting requests. Try again shortly", response)
    if response.status_code >= 500:
        if writes:
            raise ConnectorError(
                "OUTCOME_UNKNOWN",
                "Google had a problem. Check before trying again",
            )
        raise ConnectorError("PROVIDER_ERROR", "Google had a problem", retryable=True)
    raise ConnectorError("PROVIDER_ERROR", "Google refused the request")


def json_body(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Google") from None
    if not isinstance(body, dict):
        raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Google")
    return body
