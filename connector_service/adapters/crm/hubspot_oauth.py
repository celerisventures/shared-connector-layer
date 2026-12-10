"""Connecting a HubSpot account (OAuth authorization code; access tokens last 30 minutes)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import httpx

from connector_service.adapters.crm.hubspot_api import (
    API_URL, TOKEN_URL, body_of, rate_limited, send, unexpected,
)
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

AUTHORIZE_URL = "https://app.hubspot.com/oauth/authorize"
SCOPES = ("crm.objects.contacts.read", "crm.objects.companies.read", "crm.objects.deals.read", "oauth")
_BAD_APP_SETTINGS = ("invalid_client", "unauthorized_client", "invalid_redirect_uri", "invalid_scope")


def _failure(response: httpx.Response, *, refreshing: bool) -> ConnectorError:
    status = response.status_code
    if status == 429:
        return rate_limited(response)
    if status >= 500:
        return ConnectorError("PROVIDER_ERROR", "HubSpot had a problem", retryable=True)
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    if error in _BAD_APP_SETTINGS:
        return ConnectorError("INTERNAL_ERROR", "The HubSpot app settings are wrong")
    if error == "invalid_grant" or (refreshing and status in (400, 401)):
        if refreshing:
            return ConnectorError("NEEDS_RECONNECT", "Reconnect HubSpot")
        return ConnectorError("INVALID_INPUT", "The HubSpot sign-in code was not accepted")
    return ConnectorError("PROVIDER_ERROR", "HubSpot refused the request")


class HubSpotOAuth(OAuthService):
    uses_pkce = False  # HubSpot's documentation does not mention PKCE; see plan 3.3

    def __init__(
        self, client_id: str, client_secret: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not client_id or not client_secret:
            raise ConnectorError("INTERNAL_ERROR", "HUBSPOT_CLIENT_ID and HUBSPOT_CLIENT_SECRET must be set")
        self._client_id = client_id
        self._client_secret = client_secret
        self._transport = transport

    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str:
        query = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def _token_request(self, *, refreshing: bool, **data: str) -> dict:
        data = {**data, "client_id": self._client_id, "client_secret": self._client_secret}
        response = await send("POST", TOKEN_URL, data=data, transport=self._transport)
        if response.status_code != 200:
            raise _failure(response, refreshing=refreshing)
        body = body_of(response)
        if not isinstance(body.get("access_token"), str) or not body["access_token"]:
            raise unexpected()
        return body

    @staticmethod
    def _credential(body: dict) -> OAuthCredential:
        expires_in = body.get("expires_in")
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=expires_in)
            if type(expires_in) is int
            else None
        )
        scopes = body.get("scopes")
        refresh = body.get("refresh_token")
        return OAuthCredential(
            body["access_token"],
            refresh if isinstance(refresh, str) and refresh else None,
            expires_at,
            tuple(s for s in scopes if isinstance(s, str)) if isinstance(scopes, list) else (),
        )

    async def _account_label(self, body: dict) -> str:
        """The account's domain, if HubSpot will say; the connect doesn't depend on it."""
        label = f"HubSpot account {body['hub_id']}" if body.get("hub_id") else "HubSpot account"
        try:
            response = await send(
                "POST", f"{TOKEN_URL}/introspect",
                data={
                    "client_id": self._client_id, "client_secret": self._client_secret,
                    "token_type_hint": "access_token", "access_token": body["access_token"],
                },
                transport=self._transport,
            )
            if response.status_code == 200:
                domain = body_of(response).get("hub_domain")
                if isinstance(domain, str) and domain:
                    return domain
        except ConnectorError:
            pass
        return label

    async def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None
    ) -> tuple[OAuthCredential, str]:
        body = await self._token_request(
            refreshing=False, grant_type="authorization_code", code=code, redirect_uri=redirect_uri
        )
        hub = body.get("hub_id")
        credential = replace(self._credential(body), account_id=str(hub) if hub else None)
        return credential, await self._account_label(body)

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        body = await self._token_request(
            refreshing=True, grant_type="refresh_token", refresh_token=credential.refresh_token or ""
        )
        new = self._credential(body)
        return replace(new, refresh_token=new.refresh_token or credential.refresh_token)

    async def revoke(self, credential: OAuthCredential) -> None:
        # Only the legacy (v1) call is documented for this; HubSpot says v1 ends 16 February 2027.
        if not credential.refresh_token:
            return
        response = await send(
            "DELETE", f"{API_URL}/oauth/v1/refresh-tokens/{quote(credential.refresh_token, safe='')}",
            transport=self._transport,
        )
        if response.status_code not in (200, 204, 400, 404):  # already gone is as good as revoked
            raise ConnectorError("PROVIDER_ERROR", "HubSpot did not confirm the revoke", retryable=True)
