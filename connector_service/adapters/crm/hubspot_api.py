"""One call to HubSpot, and HubSpot's failures as ours.

Nothing HubSpot sends back is ever put in an error message. Redirects are never
followed, so a token can't be carried to another address.
"""

from __future__ import annotations

import httpx

from connector_service.core.errors import ConnectorError

API_URL = "https://api.hubapi.com"  # CRM reads and the legacy revoke call
TOKEN_URL = "https://api.hubspot.com/oauth/v3/token"
TIMEOUT_SECONDS = 15


def unexpected() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "Unexpected answer from HubSpot")


def rate_limited(response: httpx.Response | None = None) -> ConnectorError:
    from connector_service.core.rate_limit import rate_limited as build

    return build("HubSpot is limiting requests. Try again shortly", response)


def error_for_status(status: int, response: httpx.Response | None = None) -> ConnectorError:
    """For calls made with an access token."""
    if status == 401:
        return ConnectorError("NEEDS_RECONNECT", "Reconnect HubSpot")
    if status == 403:
        return ConnectorError("FORBIDDEN", "The HubSpot app lacks a permission it needs")
    if status == 404:
        return ConnectorError("NOT_FOUND", "Not found in HubSpot")
    if status == 400:
        return ConnectorError("INVALID_INPUT", "HubSpot did not accept the request")
    if status == 429:
        return rate_limited(response)
    if status >= 500:
        return ConnectorError("PROVIDER_ERROR", "HubSpot had a problem", retryable=True)
    return ConnectorError("PROVIDER_ERROR", "HubSpot refused the request")


async def send(
    method: str,
    url: str,
    *,
    token: str | None = None,
    params: dict | None = None,
    json: dict | None = None,
    data: dict | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        # A new client each time: async clients are not reused between requests.
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, transport=transport, follow_redirects=False
        ) as client:
            return await client.request(
                method, url, params=params, json=json, data=data, headers=headers
            )
    except httpx.HTTPError:
        # Reads only: nothing was changed, so trying again is safe.
        raise ConnectorError("PROVIDER_ERROR", "Could not reach HubSpot", retryable=True) from None


def body_of(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        raise unexpected() from None
    if not isinstance(body, dict):
        raise unexpected()
    return body


async def call_crm(
    method: str,
    path: str,
    *,
    token: str,
    params: dict | None = None,
    json: dict | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    response = await send(
        method, f"{API_URL}{path}", token=token, params=params, json=json, transport=transport
    )
    if response.status_code != 200:
        raise error_for_status(response.status_code, response)
    return body_of(response)
