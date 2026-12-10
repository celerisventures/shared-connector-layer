"""Installing the Slack app in a workspace (OAuth v2, bot token)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from connector_service.adapters.chat.slack_api import call_slack
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
BOT_SCOPES = ("chat:write", "channels:read", "channels:history", "users:read", "users:read.email")


def _credential(body: dict) -> OAuthCredential:
    token = body.get("access_token")
    if not token:
        raise ConnectorError("PROVIDER_ERROR", "Slack did not return a token")
    expires_in = body.get("expires_in")  # only with token rotation on
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in) if expires_in else None
    scopes = tuple(scope for scope in (body.get("scope") or "").split(",") if scope)
    return OAuthCredential(token, body.get("refresh_token"), expires_at, scopes)


class SlackOAuth(OAuthService):
    uses_pkce = False  # client secret only for now; see the plan, 3.3

    def __init__(
        self, client_id: str, client_secret: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not client_id or not client_secret:
            raise ConnectorError("INTERNAL_ERROR", "SLACK_CLIENT_ID and SLACK_CLIENT_SECRET must be set")
        self._client_id = client_id
        self._client_secret = client_secret
        self._transport = transport

    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str:
        query = {
            "client_id": self._client_id,
            "scope": ",".join(BOT_SCOPES),
            "redirect_uri": redirect_uri,
            "state": state,
        }
        if code_challenge:
            query.update(code_challenge=code_challenge, code_challenge_method="S256")
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def _token_request(self, **data: str) -> dict:
        data = {"client_id": self._client_id, "client_secret": self._client_secret, **data}
        return await call_slack("oauth.v2.access", data=data, transport=self._transport)

    async def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None
    ) -> tuple[OAuthCredential, str]:
        extra = {"code_verifier": code_verifier} if code_verifier else {}
        body = await self._token_request(code=code, redirect_uri=redirect_uri, **extra)
        team = body.get("team") or {}
        credential = replace(_credential(body), account_id=team.get("id"))
        return credential, team.get("name") or "Slack workspace"

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        body = await self._token_request(
            grant_type="refresh_token", refresh_token=credential.refresh_token or ""
        )
        return _credential(body)

    async def revoke(self, credential: OAuthCredential) -> None:
        try:
            await call_slack("auth.revoke", token=credential.access_token, transport=self._transport)
        except ConnectorError as error:
            if error.code != "NEEDS_RECONNECT":  # already dead is as good as revoked
                raise
