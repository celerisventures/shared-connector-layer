"""Signing in to Jira and choosing the site, against a stand-in Atlassian."""

import asyncio
import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from connector_service.adapters.issues.jira_oauth import JiraOAuth, SiteRequired
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.connections import Scope

run = asyncio.run
REDIRECT = "https://tunnel.example/v1/oauth/jira/callback"
ACME = {"id": "cloud-1", "url": "https://acme.atlassian.net", "scopes": ["read:jira-work"]}
BETA = {"id": "cloud-2", "url": "https://beta.atlassian.net", "scopes": ["read:jira-work"]}
WIKI = {"id": "cloud-3", "url": "https://wiki.atlassian.net", "scopes": ["read:confluence"]}


def atlassian(sites=(ACME,), token=None, token_status=200, seen=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        if request.url.path == "/oauth/token":
            body = token or {
                "access_token": "a1", "refresh_token": "r1", "expires_in": 3600,
                "scope": "read:jira-work offline_access",
            }
            return httpx.Response(token_status, json=body)
        assert request.url.path == "/oauth/token/accessible-resources"
        assert request.headers["Authorization"] == "Bearer a1"
        return httpx.Response(200, json=list(sites))

    return JiraOAuth("id", "secret", transport=httpx.MockTransport(handle))


def exchange(oauth, site_url=None):
    return run(oauth.exchange_code("the-code", REDIRECT, None, site_url=site_url))


def test_the_authorize_address_asks_for_offline_access():
    url = urlsplit(atlassian().authorization_url("st", REDIRECT, None))
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert (url.netloc, url.path) == ("auth.atlassian.com", "/authorize")
    assert (query["audience"], query["prompt"], query["state"], query["response_type"]) == (
        "api.atlassian.com", "consent", "st", "code")
    assert "offline_access" in query["scope"].split()


def test_the_code_is_exchanged_as_json_and_one_site_is_used():
    seen = []
    credential, label = exchange(atlassian(sites=(ACME, WIKI), seen=seen))
    assert json.loads(seen[0].content) == {
        "grant_type": "authorization_code", "code": "the-code", "redirect_uri": REDIRECT,
        "client_id": "id", "client_secret": "secret",
    }
    assert credential.instance_url == "https://api.atlassian.com/ex/jira/cloud-1"
    assert (credential.account_id, credential.refresh_token, label) == (
        "cloud-1", "r1", "acme.atlassian.net")
    assert credential.expires_at is not None


def test_several_sites_need_a_site_url():
    with pytest.raises(SiteRequired) as caught:
        exchange(atlassian(sites=(ACME, BETA)))
    assert (caught.value.code, caught.value.return_error) == ("INVALID_INPUT", "site_required")
    credential, label = exchange(atlassian(sites=(ACME, BETA)), "https://BETA.atlassian.net/jira")
    assert (credential.account_id, label) == ("cloud-2", "beta.atlassian.net")


def test_a_site_url_that_matches_nothing_is_refused_even_with_one_site():
    with pytest.raises(SiteRequired):
        exchange(atlassian(), "https://other.atlassian.net")


def test_an_account_with_no_jira_site_is_refused():
    with pytest.raises(ConnectorError) as caught:
        exchange(atlassian(sites=(WIKI,)))
    assert caught.value.code == "FORBIDDEN"


def test_a_refresh_keeps_the_rotated_token():
    token = {"access_token": "a2", "refresh_token": "r2", "expires_in": 3600}
    old = OAuthCredential("a1", "r1", instance_url="https://api.atlassian.com/ex/jira/cloud-1",
                          account_id="cloud-1")
    new = run(atlassian(token=token).refresh(old))
    assert (new.access_token, new.refresh_token, new.instance_url) == (
        "a2", "r2", old.instance_url)


@pytest.mark.parametrize(
    "status, error, code",
    [
        (403, "invalid_grant", "NEEDS_RECONNECT"),
        (400, "invalid_grant", "NEEDS_RECONNECT"),
        (401, "unauthorized_client", "INTERNAL_ERROR"),
        (429, "slow_down", "RATE_LIMITED"),
        (503, "oops", "PROVIDER_ERROR"),
    ],
)
def test_a_failed_refresh(status, error, code):
    oauth = atlassian(token={"error": error}, token_status=status)
    with pytest.raises(ConnectorError) as caught:
        run(oauth.refresh(OAuthCredential("a1", "r1")))
    assert caught.value.code == code


def test_revoke_says_it_cannot():
    with pytest.raises(ConnectorError):
        run(atlassian().revoke(OAuthCredential("a1", "r1")))


def connect_through_the_app(oauth, body):
    secret = "product-secret-for-tests"
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(secret.encode()).hexdigest()}",
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "ALLOWED_RETURN_URLS": "https://product.example/done",
        }
    )
    store = MemoryMetadataStore()
    registry = AdapterRegistry()
    registry.register("jira", real=lambda: oauth)
    client = create_app(
        settings, store=store,
        secrets=EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode()),
        oauth_adapters=registry,
    ).test_client()
    started = client.post(
        "/v1/connections/session",
        headers={"Authorization": f"Bearer {secret}"},
        json={"connector": "jira", "returnUrl": "https://product.example/done", **body},
    )
    if started.status_code != 200:
        return started, store
    state = parse_qs(urlsplit(started.get_json()["data"]["connectUrl"]).query)["state"][0]
    back = client.get("/v1/oauth/jira/callback", query_string={"code": "c", "state": state})
    return back, store


def test_a_missing_site_returns_to_the_product():
    back, store = connect_through_the_app(atlassian(sites=(ACME, BETA)), {})
    assert "status=error" in back.headers["Location"]
    assert "error=site_required" in back.headers["Location"]
    assert run(store.list_connections(Scope("voicelink"))) == []


def test_the_site_url_given_at_the_start_picks_the_site():
    back, store = connect_through_the_app(
        atlassian(sites=(ACME, BETA)), {"siteUrl": "https://beta.atlassian.net"})
    assert "status=connected" in back.headers["Location"]
    [connection] = run(store.list_connections(Scope("voicelink")))
    assert (connection.account_id, connection.account_label) == ("cloud-2", "beta.atlassian.net")


@pytest.mark.parametrize("site_url", ["http://beta.atlassian.net", 5, "https://" + "a" * 300])
def test_a_bad_site_url_is_refused(site_url):
    response, _ = connect_through_the_app(atlassian(), {"siteUrl": site_url})
    assert (response.status_code, response.get_json()["error"]["code"]) == (400, "INVALID_INPUT")
