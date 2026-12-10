"""Google OAuth for Gmail, Calendar and Drive (one client, scopes per connector)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
TIMEOUT_SECONDS = 15

GMAIL_SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
)

GCALENDAR_SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
)

# drive.readonly: list and download the user's existing Drive files.
# drive.file only sees files this app created/opened, so Browse looked empty.
GDRIVE_SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/drive.readonly",
)


def _credential(body: dict) -> OAuthCredential:
    token = body.get("access_token")
    if not token:
        raise ConnectorError("PROVIDER_ERROR", "Google did not return a token")
    expires_in = body.get("expires_in")
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in)) if expires_in else None
    )
    raw_scopes = body.get("scope") or ""
    scopes = tuple(scope for scope in raw_scopes.split() if scope)
    return OAuthCredential(token, body.get("refresh_token"), expires_at, scopes)


def _map_token_error(body: dict | None) -> ConnectorError:
    error = (body or {}).get("error")
    if error in ("invalid_grant", "invalid_token"):
        return ConnectorError("NEEDS_RECONNECT", "Reconnect Google")
    if error == "access_denied":
        return ConnectorError("FORBIDDEN", "Google access was denied")
    return ConnectorError("PROVIDER_ERROR", "Google refused the request")


class GoogleOAuth(OAuthService):
    """Shared Google sign-in. Pass the scopes for the connector being connected."""

    uses_pkce = True

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        scopes: tuple[str, ...],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not client_id or not client_secret:
            raise ConnectorError(
                "INTERNAL_ERROR", "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set"
            )
        self._client_id = client_id
        self._client_secret = client_secret
        self._scopes = scopes
        self._transport = transport

    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str:
        query = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(self._scopes),
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
        }
        if code_challenge:
            query.update(code_challenge=code_challenge, code_challenge_method="S256")
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def _post_form(self, url: str, data: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.post(url, data=data)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise ConnectorError("PROVIDER_ERROR", "Could not reach Google", retryable=True) from None
        except httpx.HTTPError:
            raise ConnectorError("PROVIDER_ERROR", "Google did not answer", retryable=True) from None
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code >= 400 or not isinstance(body, dict) or "access_token" not in body:
            if isinstance(body, dict) and body.get("error"):
                raise _map_token_error(body)
            raise ConnectorError("PROVIDER_ERROR", "Google refused the request")
        return body

    async def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None
    ) -> tuple[OAuthCredential, str]:
        data = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        if code_verifier:
            data["code_verifier"] = code_verifier
        body = await self._post_form(TOKEN_URL, data)
        credential = _credential(body)
        label = await self._account_label(credential.access_token)
        return credential, label

    async def _account_label(self, access_token: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.get(
                    USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
                )
            body = response.json()
            if isinstance(body, dict) and body.get("email"):
                return str(body["email"])
        except Exception:
            pass
        return "Google account"

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        if not credential.refresh_token:
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect Google")
        body = await self._post_form(
            TOKEN_URL,
            {
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "grant_type": "refresh_token",
                "refresh_token": credential.refresh_token,
            },
        )
        return _credential(body)

    async def revoke(self, credential: OAuthCredential) -> None:
        token = credential.refresh_token or credential.access_token
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.post(REVOKE_URL, data={"token": token})
        except httpx.HTTPError:
            raise ConnectorError("PROVIDER_ERROR", "Could not revoke Google access", retryable=True) from None
        if response.status_code not in (200, 400):
            # 400 often means already revoked
            raise ConnectorError("PROVIDER_ERROR", "Google revoke failed")
