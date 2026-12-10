"""Shared pieces for talking to Salesforce: the address check, query escaping, one call.

Nothing Salesforce sends back is ever put in an error message. Redirects are never
followed, so a token can't be carried to another address.
"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

import httpx

from connector_service.core.errors import ConnectorError

LOGIN_URL = "https://login.salesforce.com"  # production; sandbox sign-in is an open item
API_VERSION = "v62.0"  # a long-supported version; raise it when a newer one is needed
TIMEOUT_SECONDS = 15
# Where a customer's org can live (plan 3.8). Only real subdomains of these are accepted.
SALESFORCE_DOMAINS = (
    "salesforce.com", "force.com", "cloudforce.com", "salesforce-setup.com",
    "salesforce.mil", "crmforce.mil",
)
_UNSAFE = re.compile(r"[\s\\@\x00-\x1f\x7f]")


def not_allowed() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "Salesforce returned an address that is not allowed")


def unexpected() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "Unexpected answer from Salesforce")


def checked_instance_url(url) -> str:
    """The address, tidied, if it is HTTPS on a Salesforce domain. Otherwise PROVIDER_ERROR."""
    if not isinstance(url, str) or not url or _UNSAFE.search(url):
        raise not_allowed()
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise not_allowed() from None
    if (
        parts.scheme != "https" or not host or port is not None
        or parts.username is not None or parts.password is not None
        or parts.path not in ("", "/") or parts.query or parts.fragment or "?" in url or "#" in url
    ):
        raise not_allowed()
    try:
        ipaddress.ip_address(host)
        raise not_allowed()  # an address literal, never a Salesforce name
    except ValueError:
        pass
    if not any(host.endswith("." + domain) for domain in SALESFORCE_DOMAINS):
        raise not_allowed()
    return f"https://{host}"


_ESCAPES = {
    "\\": "\\\\", "'": "\\'", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t",
    "\b": "\\b", "\f": "\\f",
}


def _escaped(value: str, *, like: bool) -> str:
    out = []
    for char in value:
        if char in _ESCAPES:
            out.append(_ESCAPES[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            raise ConnectorError("INVALID_INPUT", "The search text has a character that is not allowed")
        elif like and char in "%_":
            out.append("\\" + char)
        else:
            out.append(char)
    return "".join(out)


def soql_string(value: str) -> str:
    """A SOQL string literal: whatever `value` holds, it stays inside the quotes."""
    return f"'{_escaped(value, like=False)}'"


def soql_like(value: str) -> str:
    """A LIKE pattern matching `value` anywhere; % and _ in it match only themselves."""
    return f"'%{_escaped(value, like=True)}%'"


def error_for_status(status: int, response: httpx.Response) -> ConnectorError:
    """For calls made with a session token. Only the error *code* is read, never shown."""
    if status == 401:
        return ConnectorError("NEEDS_RECONNECT", "Reconnect Salesforce")
    if status == 429:
        from connector_service.core.rate_limit import rate_limited

        return rate_limited("Salesforce is limiting requests. Try again shortly", response)
    if status == 403:
        try:
            code = response.json()[0].get("errorCode")
        except (ValueError, IndexError, KeyError, AttributeError, TypeError):
            code = None
        if code == "REQUEST_LIMIT_EXCEEDED":
            from connector_service.core.rate_limit import rate_limited

            return rate_limited("Salesforce is limiting requests. Try again shortly", response)
        return ConnectorError("FORBIDDEN", "The Salesforce user lacks a permission it needs")
    if status == 404:
        return ConnectorError("NOT_FOUND", "Not found in Salesforce")
    if status >= 500:
        return ConnectorError("PROVIDER_ERROR", "Salesforce had a problem", retryable=True)
    return ConnectorError("PROVIDER_ERROR", "Salesforce refused the request")


async def send(
    method: str,
    url: str,
    *,
    token: str | None = None,
    params: dict | None = None,
    data: dict | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        # A new client each time: async clients are not reused between requests.
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, transport=transport, follow_redirects=False
        ) as client:
            return await client.request(method, url, params=params, data=data, headers=headers)
    except httpx.HTTPError:
        # Reads and token calls only: trying again is safe.
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Salesforce", retryable=True) from None


def body_of(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        raise unexpected() from None
    if not isinstance(body, dict):
        raise unexpected()
    return body


async def run_query(
    instance_url, token: str, soql: str, transport: httpx.AsyncBaseTransport | None
) -> list[dict]:
    base = checked_instance_url(instance_url)  # checked on every call, not just at sign-in
    response = await send(
        "GET", f"{base}/services/data/{API_VERSION}/query", token=token,
        params={"q": soql}, transport=transport,
    )
    if response.status_code != 200:
        raise error_for_status(response.status_code, response)
    records = body_of(response).get("records")
    if not isinstance(records, list):
        raise unexpected()
    return records
