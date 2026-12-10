"""Microsoft Graph mail helpers. Prefer immutable IDs. Never put vendor bodies in errors."""

from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

import httpx

from connector_service.core.errors import ConnectorError
from connector_service.core.rate_limit import rate_limited

GRAPH = "https://graph.microsoft.com/v1.0/"
TIMEOUT_SECONDS = 20
IMMUTABLE = {"Prefer": 'IdType="ImmutableId"'}


def refuse_header_injection(*parts: str) -> None:
    for part in parts:
        if "\n" in part or "\r" in part:
            raise ConnectorError(
                "INVALID_INPUT", "Addresses and subject must not contain line breaks"
            )


def require_graph_url(url: str) -> str:
    """Only follow Microsoft Graph URLs so page_token/cursor cannot steal the token."""
    if not url.startswith(GRAPH):
        raise ConnectorError(
            "INVALID_INPUT", "Mail page links must stay on Microsoft Graph"
        )
    return url


async def call_graph(
    method: str,
    path: str,
    *,
    token: str,
    params: dict | None = None,
    json_body: dict | None = None,
    writes: bool = False,
    absolute_url: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict | None:
    """Call Graph. Returns JSON dict, or None for empty 202/204 bodies."""
    headers = {"Authorization": f"Bearer {token}", **IMMUTABLE}
    if absolute_url is not None:
        url = require_graph_url(absolute_url)
        client_kwargs: dict = {"timeout": TIMEOUT_SECONDS, "transport": transport}
    else:
        url = path
        client_kwargs = {
            "timeout": TIMEOUT_SECONDS,
            "transport": transport,
            "base_url": GRAPH,
        }
    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            response = await client.request(
                method,
                url,
                headers=headers,
                params=params,
                json=json_body,
            )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Microsoft", retryable=True) from None
    except httpx.HTTPError:
        if writes:
            raise ConnectorError(
                "OUTCOME_UNKNOWN",
                "Microsoft did not answer. Check before trying again",
            ) from None
        raise ConnectorError("PROVIDER_ERROR", "Microsoft did not answer", retryable=True) from None

    if response.status_code in (200, 201, 202):
        if not response.content:
            return None
        try:
            body = response.json()
        except ValueError:
            raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Microsoft") from None
        if not isinstance(body, dict):
            raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Microsoft")
        return body
    if response.status_code == 204:
        return None
    if response.status_code == 401:
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Microsoft")
    if response.status_code == 403:
        raise ConnectorError("FORBIDDEN", "Microsoft refused this action")
    if response.status_code == 404:
        raise ConnectorError("NOT_FOUND", "Not found")
    if response.status_code == 409:
        # Graph subscriptions refuse a second watch on the same resource.
        raise ConnectorError("PROVIDER_ERROR", "Already exists")
    if response.status_code == 410:
        raise ConnectorError("CURSOR_EXPIRED", "Mail sync cursor is no longer valid")
    if response.status_code == 429:
        raise rate_limited("Microsoft is limiting requests. Try again shortly", response)
    if response.status_code >= 500:
        if writes:
            raise ConnectorError(
                "OUTCOME_UNKNOWN",
                "Microsoft had a problem. Check before trying again",
            )
        raise ConnectorError("PROVIDER_ERROR", "Microsoft had a problem", retryable=True)
    raise ConnectorError("PROVIDER_ERROR", "Microsoft refused the request")


def graph_url(path: str) -> str:
    return urljoin(GRAPH, path.lstrip("/"))


def recipient(address: str) -> dict[str, Any]:
    return {"emailAddress": {"address": address}}
