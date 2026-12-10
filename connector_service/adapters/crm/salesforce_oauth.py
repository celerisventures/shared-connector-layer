"""Connecting a Salesforce org (OAuth authorization code with PKCE)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

import httpx

from connector_service.adapters.crm.salesforce_api import (
    LOGIN_URL, body_of, checked_instance_url, send, unexpected,
)
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

SCOPES = ("api", "refresh_token")  # refresh_token is what makes Salesforce issue a refresh token
# Salesforce says nothing about when the session token ends, so assume the shortest
# session an org allows and renew a little before it.
ASSUMED_LIFETIME = timedelta(minutes=15)
_BAD_APP_SETTINGS = (
    "invalid_client_id", "invalid_client", "unauthorized_client", "redirect_uri_mismatch",
    "invalid_request", "unsupported_grant_type",
)


def _failure(response: httpx.Response, *, refreshing: bool) -> ConnectorError:
    status = response.status_code
    if status == 429:
        from connector_service.core.rate_limit import rate_limited

        return rate_limited("Salesforce is limiting requests. Try again shortly", response)
    if status >= 500:
        return ConnectorError("PROVIDER_ERROR", "Salesforce had a problem", retryable=True)
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    if error in _BAD_APP_SETTINGS:
        return ConnectorError("INTERNAL_ERROR", "The Salesforce app settings are wrong")
    if error == "invalid_grant" or (refreshing and status in (400, 401)):
        if refreshing:
            return ConnectorError("NEEDS_RECONNECT", "Reconnect Salesforce")
        return ConnectorError("INVALID_INPUT", "The Salesforce sign-in code was not accepted")
    return ConnectorError("PROVIDER_ERROR", "Salesforce refused the request")


class SalesforceOAuth(OAuthService):
    uses_pkce = True  # see plan 3.3

    def __init__(
        self, client_id: str, client_secret: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not client_id or not client_secret:
            raise ConnectorError(
                "INTERNAL_ERROR", "SALESFORCE_CLIENT_ID and SALESFORCE_CLIENT_SECRET must be set"
            )
        self._client_id = client_id
        self._client_secret = client_secret
        self._transport = transport

    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str:
        query = {
            "response_type": "code",
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
        }
        if code_challenge:
            query.update(code_challenge=code_challenge, code_challenge_method="S256")
        return f"{LOGIN_URL}/services/oauth2/authorize?{urlencode(query)}"

    async def _token_request(self, *, refreshing: bool, **data: str) -> dict:
        data = {**data, "client_id": self._client_id, "client_secret": self._client_secret}
        response = await send("POST", f"{LOGIN_URL}/services/oauth2/token", data=data, transport=self._transport)
        if response.status_code != 200:
            raise _failure(response, refreshing=refreshing)
        body = body_of(response)
        if not isinstance(body.get("access_token"), str) or not body["access_token"]:
            raise unexpected()
        return body

    async def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None
    ) -> tuple[OAuthCredential, str]:
        extra = {"code_verifier": code_verifier} if code_verifier else {}
        body = await self._token_request(
            refreshing=False, grant_type="authorization_code", code=code,
            redirect_uri=redirect_uri, **extra,
        )
        instance_url = checked_instance_url(body.get("instance_url"))
        refresh = body.get("refresh_token")
        scope = body.get("scope")
        credential = OAuthCredential(
            body["access_token"],
            refresh if isinstance(refresh, str) and refresh else None,
            datetime.now(timezone.utc) + ASSUMED_LIFETIME,
            tuple(scope.split()) if isinstance(scope, str) else (),
            instance_url,
            # "id" is .../id/<orgId>/<userId>
            account_id=str(body.get("id", "")).rstrip("/").split("/")[-2] if "/id/" in str(body.get("id", "")) else None,
        )
        return credential, urlsplit(instance_url).hostname or "Salesforce org"

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        body = await self._token_request(
            refreshing=True, grant_type="refresh_token", refresh_token=credential.refresh_token or ""
        )
        # The org's address can change; take a new one only if it passes the same check.
        instance_url = (
            checked_instance_url(body["instance_url"])
            if body.get("instance_url") is not None
            else credential.instance_url
        )
        rotated = body.get("refresh_token")  # sent only when the app rotates refresh tokens
        return replace(
            credential,
            access_token=body["access_token"],
            refresh_token=rotated if isinstance(rotated, str) and rotated else credential.refresh_token,
            expires_at=datetime.now(timezone.utc) + ASSUMED_LIFETIME,
            instance_url=instance_url,
        )

    async def revoke(self, credential: OAuthCredential) -> None:
        token = credential.refresh_token or credential.access_token  # revoking one ends both
        response = await send(
            "POST", f"{LOGIN_URL}/services/oauth2/revoke", data={"token": token}, transport=self._transport
        )
        if response.status_code not in (200, 400):  # 400: already invalid, as good as revoked
            raise ConnectorError("PROVIDER_ERROR", "Salesforce did not confirm the revoke", retryable=True)
