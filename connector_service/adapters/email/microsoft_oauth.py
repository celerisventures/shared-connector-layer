"""Microsoft OAuth (shared for Outlook, Teams; later OneDrive). Connector scopes vary."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

TIMEOUT_SECONDS = 15

# Graph delegated scopes for Outlook mail (B5/B6). offline_access keeps a refresh token.
OUTLOOK_SCOPES = (
    "openid",
    "email",
    "profile",
    "offline_access",
    "https://graph.microsoft.com/Mail.ReadWrite",
    "https://graph.microsoft.com/Mail.Send",
    "https://graph.microsoft.com/User.Read",
)

# Teams channel chat (CONNECTOR_TEAMS_GUIDE). Several need admin consent.
TEAMS_SCOPES = (
    "openid",
    "email",
    "profile",
    "offline_access",
    "https://graph.microsoft.com/User.Read",
    "https://graph.microsoft.com/User.ReadBasic.All",
    "https://graph.microsoft.com/Team.ReadBasic.All",
    "https://graph.microsoft.com/Channel.ReadBasic.All",
    "https://graph.microsoft.com/ChannelMessage.Send",
    "https://graph.microsoft.com/ChannelMessage.Read.All",
)


def teams_tenant(tenant: str) -> str:
    """Work accounts only: map `common` to `organizations` for Teams."""
    value = (tenant or "common").strip() or "common"
    return "organizations" if value == "common" else value


def _tenant_from_id_token(id_token: str | None) -> str | None:
    """Read `tid` from Microsoft's id_token (unsigned decode; token is from their endpoint)."""
    if not id_token or id_token.count(".") < 2:
        return None
    payload = id_token.split(".")[1]
    padding = "=" * (-len(payload) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + padding))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    tid = data.get("tid")
    return str(tid) if tid else None


def _credential(body: dict) -> OAuthCredential:
    token = body.get("access_token")
    if not token:
        raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return a token")
    expires_in = body.get("expires_in")
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in)) if expires_in else None
    )
    raw_scopes = body.get("scope") or ""
    scopes = tuple(scope for scope in raw_scopes.split() if scope)
    return OAuthCredential(
        token,
        body.get("refresh_token"),
        expires_at,
        scopes,
        account_id=_tenant_from_id_token(body.get("id_token")),
    )


def _map_token_error(body: dict | None) -> ConnectorError:
    error = (body or {}).get("error")
    if error in ("invalid_grant", "invalid_token", "interaction_required"):
        return ConnectorError("NEEDS_RECONNECT", "Reconnect Microsoft")
    if error == "access_denied":
        return ConnectorError("FORBIDDEN", "Microsoft access was denied")
    return ConnectorError("PROVIDER_ERROR", "Microsoft refused the request")


class MicrosoftOAuth(OAuthService):
    """Shared Microsoft sign-in. Pass scopes for the connector being connected."""

    uses_pkce = True

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        scopes: tuple[str, ...],
        *,
        tenant: str = "common",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not client_id or not client_secret:
            raise ConnectorError(
                "INTERNAL_ERROR",
                "MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET must be set",
            )
        self._client_id = client_id
        self._client_secret = client_secret
        self._scopes = scopes
        self._tenant = (tenant or "common").strip() or "common"
        self._transport = transport

    @property
    def _authorize_url(self) -> str:
        return f"https://login.microsoftonline.com/{self._tenant}/oauth2/v2.0/authorize"

    @property
    def _token_url(self) -> str:
        return f"https://login.microsoftonline.com/{self._tenant}/oauth2/v2.0/token"

    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str:
        query = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(self._scopes),
            "state": state,
            "response_mode": "query",
        }
        if code_challenge:
            query.update(code_challenge=code_challenge, code_challenge_method="S256")
        return f"{self._authorize_url}?{urlencode(query)}"

    async def _post_form(self, url: str, data: dict) -> dict:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.post(url, data=data)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise ConnectorError(
                "PROVIDER_ERROR", "Could not reach Microsoft", retryable=True
            ) from None
        except httpx.HTTPError:
            raise ConnectorError(
                "PROVIDER_ERROR", "Microsoft did not answer", retryable=True
            ) from None
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code >= 400 or not isinstance(body, dict) or "access_token" not in body:
            if isinstance(body, dict) and body.get("error"):
                raise _map_token_error(body)
            raise ConnectorError("PROVIDER_ERROR", "Microsoft refused the request")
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
            "scope": " ".join(self._scopes),
        }
        if code_verifier:
            data["code_verifier"] = code_verifier
        body = await self._post_form(self._token_url, data)
        credential = _credential(body)
        label = await self._account_label(credential.access_token)
        return credential, label

    async def _account_label(self, access_token: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.get(
                    "https://graph.microsoft.com/v1.0/me",
                    headers={"Authorization": f"Bearer {access_token}"},
                    params={"$select": "mail,userPrincipalName,displayName"},
                )
            body = response.json()
            if isinstance(body, dict):
                return str(body.get("mail") or body.get("userPrincipalName") or "Microsoft account")
        except Exception:
            pass
        return "Microsoft account"

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        if not credential.refresh_token:
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect Microsoft")
        body = await self._post_form(
            self._token_url,
            {
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "grant_type": "refresh_token",
                "refresh_token": credential.refresh_token,
                "scope": " ".join(self._scopes),
            },
        )
        refreshed = _credential(body)
        # Microsoft sometimes omits refresh_token / id_token on refresh; keep the old ones.
        refresh_token = refreshed.refresh_token or credential.refresh_token
        account_id = refreshed.account_id or credential.account_id
        scopes = refreshed.scopes or credential.scopes
        if (
            refresh_token != refreshed.refresh_token
            or account_id != refreshed.account_id
            or scopes != refreshed.scopes
        ):
            return OAuthCredential(
                refreshed.access_token,
                refresh_token,
                refreshed.expires_at,
                scopes,
                account_id=account_id,
            )
        return refreshed

    async def revoke(self, credential: OAuthCredential) -> None:
        # Delegated Outlook tokens have no Google-style revoke URL. /logout does not
        # invalidate the refresh token — do not report success. Disconnect still clears
        # our stored secret; revoked=false tells the product the vendor token may live on.
        raise ConnectorError(
            "PROVIDER_ERROR",
            "Microsoft does not support revoking this token from the connector",
        )
