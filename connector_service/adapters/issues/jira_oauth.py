"""Connecting a Jira Cloud site (Atlassian OAuth 2.0, rotating refresh tokens).

Nothing Atlassian sends back is put in an error message.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

import httpx

from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.rate_limit import rate_limited
from connector_service.ports.oauth_service import OAuthService

AUTHORIZE_URL = "https://auth.atlassian.com/authorize"
TOKEN_URL = "https://auth.atlassian.com/oauth/token"
SITES_URL = "https://api.atlassian.com/oauth/token/accessible-resources"
GATEWAY = "https://api.atlassian.com/ex/jira"
TIMEOUT_SECONDS = 15
SCOPES = (
    "read:jira-work", "write:jira-work", "read:jira-user", "manage:jira-webhook", "offline_access",
    # What Atlassian lists for receiving issue and comment webhooks.
    "read:issue-details:jira", "read:comment:jira", "read:comment.property:jira",
    "read:epic:jira-software", "read:group:jira", "read:issue.property:jira",
    "read:issue-type:jira", "read:project:jira", "read:project-role:jira", "read:status:jira",
    "read:user:jira",
)


class SiteRequired(ConnectorError):
    """Which site? `return_error` is what the product's return address is told."""

    return_error = "site_required"

    def __init__(self) -> None:
        super().__init__("INVALID_INPUT", "Say which Jira site to connect with siteUrl")


def _unexpected() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "Unexpected answer from Atlassian")


def _failure(response: httpx.Response, *, refreshing: bool) -> ConnectorError:
    status = response.status_code
    if status == 429:
        return rate_limited("Atlassian is limiting requests. Try again shortly", response)
    if status >= 500:
        return ConnectorError("PROVIDER_ERROR", "Atlassian had a problem", retryable=True)
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    if error in ("invalid_client", "unauthorized_client", "access_denied"):
        return ConnectorError("INTERNAL_ERROR", "The Jira app settings are wrong")
    if error == "invalid_grant" or (refreshing and status in (400, 401, 403)):
        if refreshing:
            return ConnectorError("NEEDS_RECONNECT", "Reconnect Jira")
        return ConnectorError("INVALID_INPUT", "The Jira sign-in code was not accepted")
    return ConnectorError("PROVIDER_ERROR", "Atlassian refused the request")


def _host(url) -> str:
    return (urlsplit(url).hostname or "") if isinstance(url, str) else ""


class JiraOAuth(OAuthService):
    uses_pkce = False
    takes_site = True

    def __init__(
        self, client_id: str, client_secret: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not client_id or not client_secret:
            raise ConnectorError("INTERNAL_ERROR", "JIRA_CLIENT_ID and JIRA_CLIENT_SECRET must be set")
        self._client_id = client_id
        self._client_secret = client_secret
        self._transport = transport

    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str:
        query = {
            "audience": "api.atlassian.com",
            "client_id": self._client_id,
            "scope": " ".join(SCOPES),
            "redirect_uri": redirect_uri,
            "state": state,
            "response_type": "code",
            "prompt": "consent",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                timeout=TIMEOUT_SECONDS, transport=self._transport, follow_redirects=False
            ) as client:
                return await client.request(method, url, **kwargs)
        except httpx.HTTPError:
            raise ConnectorError("PROVIDER_ERROR", "Could not reach Atlassian", retryable=True) from None

    async def _token(self, *, refreshing: bool, **data: str) -> OAuthCredential:
        data = {**data, "client_id": self._client_id, "client_secret": self._client_secret}
        response = await self._send("POST", TOKEN_URL, json=data)
        if response.status_code != 200:
            raise _failure(response, refreshing=refreshing)
        try:
            body = response.json()
            access = body["access_token"]
        except (ValueError, KeyError, TypeError):
            raise _unexpected() from None
        if not isinstance(access, str) or not access:
            raise _unexpected()
        refresh, expires_in, scope = (body.get(k) for k in ("refresh_token", "expires_in", "scope"))
        return OAuthCredential(
            access,
            refresh if isinstance(refresh, str) and refresh else None,
            datetime.now(timezone.utc) + timedelta(seconds=expires_in)
            if type(expires_in) is int else None,
            tuple(scope.split()) if isinstance(scope, str) else (),
        )

    async def _site(self, access_token: str, site_url: str | None) -> tuple[str, str]:
        """(cloud id, host) of the one site this connection is for."""
        response = await self._send(
            "GET", SITES_URL, headers={"Authorization": f"Bearer {access_token}"}
        )
        if response.status_code != 200:
            raise _failure(response, refreshing=False)
        try:
            sites = {
                str(s["id"]): _host(s["url"])
                for s in response.json()
                if "read:jira-work" in s.get("scopes", ())
            }
        except (ValueError, KeyError, TypeError, AttributeError):
            raise _unexpected() from None
        if not sites:
            raise ConnectorError("FORBIDDEN", "This Atlassian account has no Jira site to connect")
        if site_url:
            wanted = _host(site_url)
            matches = [cloud for cloud, host in sites.items() if host == wanted]
        else:
            matches = list(sites)
        if len(matches) != 1:
            raise SiteRequired()
        return matches[0], sites[matches[0]]

    async def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None, site_url: str | None = None
    ) -> tuple[OAuthCredential, str]:
        credential = await self._token(
            refreshing=False, grant_type="authorization_code", code=code, redirect_uri=redirect_uri
        )
        cloud_id, host = await self._site(credential.access_token, site_url)
        credential = replace(credential, instance_url=f"{GATEWAY}/{cloud_id}", account_id=cloud_id)
        return credential, host

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        new = await self._token(
            refreshing=True, grant_type="refresh_token", refresh_token=credential.refresh_token or ""
        )
        return replace(
            credential,
            access_token=new.access_token,
            refresh_token=new.refresh_token or credential.refresh_token,
            expires_at=new.expires_at,
            scopes=new.scopes or credential.scopes,
        )

    async def revoke(self, credential: OAuthCredential) -> None:
        # Atlassian documents no revoke call; the user removes the app in their account.
        raise ConnectorError("PROVIDER_ERROR", "Jira has no way to revoke from here")
