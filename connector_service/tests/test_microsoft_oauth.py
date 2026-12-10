"""Microsoft OAuth against made-up token responses (B5 / Teams T2)."""

import asyncio
import base64
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from connector_service.adapters.email.microsoft_oauth import (
    OUTLOOK_SCOPES,
    TEAMS_SCOPES,
    MicrosoftOAuth,
    teams_tenant,
)
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
REDIRECT = "https://tunnel.example/v1/oauth/outlook/callback"


def _id_token(tid: str) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"tid": tid}).encode()).decode().rstrip("=")
    )
    return f"{header}.{payload}.sig"


def microsoft(replies, tenant="common", scopes=OUTLOOK_SCOPES):
    requests = []
    queue = list(replies)

    def handle(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body)

    adapter = MicrosoftOAuth(
        "ms-client",
        "ms-secret",
        scopes,
        tenant=tenant,
        transport=httpx.MockTransport(handle),
    )
    return adapter, requests


def test_authorization_url_uses_pkce_and_outlook_scopes():
    adapter, _ = microsoft([])
    assert adapter.uses_pkce is True
    url = urlsplit(adapter.authorization_url("state-1", REDIRECT, "challenge"))
    assert url.netloc == "login.microsoftonline.com"
    assert url.path.endswith("/common/oauth2/v2.0/authorize")
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert query["client_id"] == "ms-client"
    assert query["code_challenge"] == "challenge"
    for scope in ("offline_access", "https://graph.microsoft.com/Mail.Send"):
        assert scope in query["scope"]


def test_exchange_returns_token_and_email_label():
    adapter, requests = microsoft(
        [
            (
                200,
                {
                    "access_token": "at-1",
                    "refresh_token": "rt-1",
                    "id_token": _id_token("tenant-guid-1"),
                    "expires_in": 3600,
                    "scope": " ".join(OUTLOOK_SCOPES),
                },
            ),
            (200, {"mail": "asha@contoso.com", "userPrincipalName": "asha@contoso.com"}),
        ]
    )
    credential, label = run(adapter.exchange_code("the-code", REDIRECT, "verifier"))
    assert credential.access_token == "at-1"
    assert credential.refresh_token == "rt-1"
    assert credential.account_id == "tenant-guid-1"
    assert label == "asha@contoso.com"
    assert "code_verifier" in requests[0].content.decode()


def test_teams_uses_organizations_tenant_and_teams_scopes():
    assert teams_tenant("common") == "organizations"
    assert teams_tenant("contoso-tid") == "contoso-tid"
    adapter, _ = microsoft([], tenant=teams_tenant("common"), scopes=TEAMS_SCOPES)
    url = urlsplit(
        adapter.authorization_url(
            "state-1", "https://tunnel.example/v1/oauth/teams/callback", "challenge"
        )
    )
    assert url.path.endswith("/organizations/oauth2/v2.0/authorize")
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert "https://graph.microsoft.com/ChannelMessage.Read.All" in query["scope"]


def test_invalid_grant_needs_reconnect():
    adapter, _ = microsoft([(400, {"error": "invalid_grant"})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.refresh(OAuthCredential("at", "rt")))
    assert caught.value.code == "NEEDS_RECONNECT"


def test_refresh_keeps_old_token_when_omitted_and_saves_rotated_when_sent():
    adapter, _ = microsoft(
        [
            (200, {"access_token": "at-2", "expires_in": 3600}),
            (
                200,
                {
                    "access_token": "at-3",
                    "refresh_token": "rt-rotated",
                    "expires_in": 3600,
                },
            ),
        ]
    )
    kept = run(adapter.refresh(OAuthCredential("at-1", "rt-1")))
    assert kept.access_token == "at-2"
    assert kept.refresh_token == "rt-1"
    rotated = run(adapter.refresh(kept))
    assert rotated.refresh_token == "rt-rotated"


def test_revoke_does_not_pretend_logout_succeeds():
    adapter, requests = microsoft([])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.revoke(OAuthCredential("at", "rt")))
    assert caught.value.code == "PROVIDER_ERROR"
    assert requests == []


def test_missing_client_config_fails_clearly():
    with pytest.raises(ConnectorError) as caught:
        MicrosoftOAuth("", "", OUTLOOK_SCOPES)
    assert caught.value.code == "INTERNAL_ERROR"
