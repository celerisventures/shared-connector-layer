"""Slack's side of OAuth, against made-up Slack responses."""

import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
REDIRECT = "https://tunnel.example/v1/oauth/slack/callback"
INSTALLED = {
    "ok": True,
    "access_token": "xoxb-new",
    "token_type": "bot",
    "scope": "chat:write,channels:read",
    "team": {"id": "T1", "name": "Test workspace"},
}


def slack(reply=INSTALLED, status=200, client_id="client-1", client_secret="s3cret-slack"):
    from connector_service.adapters.chat.slack_oauth import SlackOAuth

    requests = []

    def handle(request):
        requests.append(request)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return httpx.Response(status, text=reply)
        return httpx.Response(status, json=reply)

    adapter = SlackOAuth(client_id, client_secret, transport=httpx.MockTransport(handle))
    return adapter, requests


def form(request):
    return {name: values[0] for name, values in parse_qs(request.content.decode()).items()}


def test_authorization_url_asks_slack_for_the_agreed_scopes():
    adapter, _ = slack()
    url = urlsplit(adapter.authorization_url("the-state", REDIRECT, None))
    assert (url.scheme, url.netloc, url.path) == ("https", "slack.com", "/oauth/v2/authorize")
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert query == {
        "client_id": "client-1",
        "scope": "chat:write,channels:read,channels:history,users:read,users:read.email",
        "redirect_uri": REDIRECT,
        "state": "the-state",
    }
    assert adapter.uses_pkce is False


def test_code_challenge_is_added_when_given():
    adapter, _ = slack()
    query = parse_qs(urlsplit(adapter.authorization_url("s", REDIRECT, "abc")).query)
    assert (query["code_challenge"], query["code_challenge_method"]) == (["abc"], ["S256"])


def test_exchange_returns_the_bot_token_and_workspace_name():
    adapter, requests = slack()
    credential, label = run(adapter.exchange_code("the-code", REDIRECT, None))
    assert credential == OAuthCredential(
        "xoxb-new", scopes=("chat:write", "channels:read"), account_id="T1"
    )
    assert label == "Test workspace"
    [request] = requests
    assert str(request.url) == "https://slack.com/api/oauth.v2.access"
    assert form(request) == {
        "client_id": "client-1",
        "client_secret": "s3cret-slack",
        "code": "the-code",
        "redirect_uri": REDIRECT,
    }


def test_refresh_sends_the_refresh_token_and_sets_the_expiry():
    adapter, requests = slack(
        {"ok": True, "access_token": "xoxb-2", "refresh_token": "r2", "expires_in": 3600}
    )
    credential = run(adapter.refresh(OAuthCredential("xoxb-1", "r1")))
    assert (credential.access_token, credential.refresh_token) == ("xoxb-2", "r2")
    left = credential.expires_at - datetime.now(timezone.utc)
    assert timedelta(minutes=59) < left <= timedelta(hours=1)
    assert form(requests[0])["grant_type"] == "refresh_token"
    assert form(requests[0])["refresh_token"] == "r1"


def test_revoke_calls_slack_with_the_token_in_the_header():
    adapter, requests = slack({"ok": True, "revoked": True})
    run(adapter.revoke(OAuthCredential("xoxb-1")))
    assert str(requests[0].url) == "https://slack.com/api/auth.revoke"
    assert requests[0].headers["Authorization"] == "Bearer xoxb-1"


def test_revoking_a_dead_token_is_not_an_error():
    adapter, _ = slack({"ok": False, "error": "token_revoked"})
    run(adapter.revoke(OAuthCredential("xoxb-1")))


@pytest.mark.parametrize(
    "reply, status, code",
    [
        ({"ok": False, "error": "invalid_code"}, 200, "INVALID_INPUT"),
        ({"ok": False, "error": "code_already_used"}, 200, "INVALID_INPUT"),
        ({"ok": False, "error": "bad_client_secret"}, 200, "INTERNAL_ERROR"),
        ({"ok": False, "error": "invalid_refresh_token"}, 200, "NEEDS_RECONNECT"),
        ({"ok": False, "error": "token_revoked"}, 200, "NEEDS_RECONNECT"),
        ({"ok": False, "error": "ratelimited"}, 200, "RATE_LIMITED"),
        ({"ok": False}, 429, "RATE_LIMITED"),
        ({"ok": False, "error": "something_new"}, 200, "PROVIDER_ERROR"),
        ("<html>vendor page</html>", 503, "PROVIDER_ERROR"),
        ("[1]", 200, "PROVIDER_ERROR"),
        ({"ok": True}, 200, "PROVIDER_ERROR"),
        (httpx.ConnectTimeout("xoxb in message"), 200, "PROVIDER_ERROR"),
    ],
)
def test_slack_failures_become_agreed_errors_without_vendor_text(reply, status, code):
    adapter, _ = slack(reply, status)
    with pytest.raises(ConnectorError) as caught:
        run(adapter.exchange_code("c", REDIRECT, None))
    assert caught.value.code == code
    for leaked in ("xoxb", "vendor page", "something_new", "s3cret"):
        assert leaked not in caught.value.message


@pytest.mark.parametrize("client_id, client_secret", [("", "s"), ("c", "")])
def test_missing_app_settings_are_reported(client_id, client_secret):
    with pytest.raises(ConnectorError) as caught:
        slack(client_id=client_id, client_secret=client_secret)
    assert caught.value.code == "INTERNAL_ERROR"
    assert "SLACK_CLIENT" in caught.value.message


def test_slack_is_registered_for_sign_in():
    from connector_service.config.registry import oauth_adapters

    assert "slack" in oauth_adapters._factories
