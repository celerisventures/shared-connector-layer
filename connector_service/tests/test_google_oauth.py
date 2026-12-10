"""Google OAuth against made-up Google responses."""

import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from connector_service.adapters.email.google_oauth import GMAIL_SCOPES, GoogleOAuth
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
REDIRECT = "https://tunnel.example/v1/oauth/gmail/callback"


def google(replies, client_id="google-client", client_secret="google-secret"):
    requests = []
    queue = list(replies)

    def handle(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    adapter = GoogleOAuth(
        client_id, client_secret, GMAIL_SCOPES, transport=httpx.MockTransport(handle)
    )
    return adapter, requests


def form(request):
    return {name: values[0] for name, values in parse_qs(request.content.decode()).items()}


def test_authorization_url_uses_pkce_and_gmail_scopes():
    adapter, _ = google([])
    assert adapter.uses_pkce is True
    url = urlsplit(adapter.authorization_url("state-1", REDIRECT, "challenge"))
    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "accounts.google.com",
        "/o/oauth2/v2/auth",
    )
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert query["client_id"] == "google-client"
    assert query["redirect_uri"] == REDIRECT
    assert query["state"] == "state-1"
    assert query["code_challenge"] == "challenge"
    assert query["code_challenge_method"] == "S256"
    assert query["access_type"] == "offline"
    for scope in GMAIL_SCOPES:
        assert scope in query["scope"]


def test_exchange_returns_token_and_email_label():
    adapter, requests = google(
        [
            (
                200,
                {
                    "access_token": "ya29-access",
                    "refresh_token": "refresh-1",
                    "expires_in": 3600,
                    "scope": " ".join(GMAIL_SCOPES),
                },
            ),
            (200, {"email": "asha@example.com"}),
        ]
    )
    credential, label = run(adapter.exchange_code("the-code", REDIRECT, "verifier"))
    assert credential.access_token == "ya29-access"
    assert credential.refresh_token == "refresh-1"
    assert label == "asha@example.com"
    assert form(requests[0])["code_verifier"] == "verifier"
    assert str(requests[0].url) == "https://oauth2.googleapis.com/token"


def test_refresh_and_revoked_grant():
    adapter, _ = google(
        [
            (
                200,
                {"access_token": "ya29-new", "expires_in": 1800, "scope": "email"},
            )
        ]
    )
    old = OAuthCredential("old", refresh_token="refresh-1")
    new = run(adapter.refresh(old))
    assert new.access_token == "ya29-new"
    assert new.expires_at is not None

    bad, _ = google([(400, {"error": "invalid_grant"})])
    with pytest.raises(ConnectorError) as caught:
        run(bad.refresh(OAuthCredential("x", refresh_token="dead")))
    assert caught.value.code == "NEEDS_RECONNECT"
