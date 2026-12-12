"""One call to Jira, and Jira's failures as ours.

Calls go to the connection's own site through Atlassian's gateway. Nothing Jira
sends back is put in an error message, and redirects are never followed.
"""

from __future__ import annotations

import httpx

from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.rate_limit import rate_limited

GATEWAY_PREFIX = "https://api.atlassian.com/ex/jira/"
TIMEOUT_SECONDS = 15


def unexpected() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "Unexpected answer from Jira")


def _unknown() -> ConnectorError:
    return ConnectorError(
        "OUTCOME_UNKNOWN", "Jira may have made the change. Check before trying again"
    )


def _refused_fields(response: httpx.Response) -> str:
    """Only the names of the fields, never what Jira said about them."""
    try:
        names = sorted(str(name)[:64] for name in response.json().get("errors", {}))
    except (ValueError, AttributeError, TypeError):
        names = []
    return f"Jira did not accept: {', '.join(names)}" if names else "Jira did not accept the request"


def _error(response: httpx.Response, *, writes: bool) -> ConnectorError:
    status = response.status_code
    if status == 401:
        return ConnectorError("NEEDS_RECONNECT", "Reconnect Jira")
    if status == 403:
        return ConnectorError("FORBIDDEN", "This Jira account is not allowed to do that")
    if status == 404:
        return ConnectorError("NOT_FOUND", "Not found in Jira")
    if status == 400:
        return ConnectorError("INVALID_INPUT", _refused_fields(response))
    if status == 429:
        return rate_limited("Jira is limiting requests. Try again shortly", response)
    if status >= 500:
        return _unknown() if writes else ConnectorError(
            "PROVIDER_ERROR", "Jira had a problem", retryable=True
        )
    return ConnectorError("PROVIDER_ERROR", "Jira refused the request")


async def call_jira(
    method: str,
    path: str,
    *,
    credential,
    params: dict | None = None,
    json: dict | None = None,
    writes: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
):
    """`path` is under /rest/api/3. An empty answer gives {}."""
    base = credential.instance_url if isinstance(credential, OAuthCredential) else None
    if not base or not base.startswith(GATEWAY_PREFIX):
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Jira")
    try:
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, transport=transport, follow_redirects=False
        ) as client:
            response = await client.request(
                method, f"{base}/rest/api/3/{path}", params=params, json=json,
                headers={"Authorization": f"Bearer {credential.access_token}",
                         "Accept": "application/json"},
            )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        # Never reached Jira, so trying again is safe.
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Jira", retryable=True) from None
    except httpx.HTTPError:
        if writes:
            raise _unknown() from None
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Jira", retryable=True) from None
    if response.status_code not in (200, 201, 202, 204):
        raise _error(response, writes=writes)
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        raise unexpected() from None
