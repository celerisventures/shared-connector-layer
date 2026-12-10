"""Salesforce through the real app: connect with PKCE, read, refresh (A13). Salesforce is a stand-in."""

import base64
import hashlib
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx

from connector_service.adapters.crm.salesforce_crm import SalesforceCRM
from connector_service.adapters.crm.salesforce_oauth import SalesforceOAuth
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.tests.test_salesforce import CONTACT_ROW, INSTANCE, TOKEN_REPLY, rows
from connector_service.tests.test_hubspot import form
from connector_service.tests.test_oauth_flow import (
    HEADERS, OWNER, PUBLIC, RETURN_URL, SECRET, redirected, run,
)

MOVED = "https://acme.my.salesforce-setup.com"


class World:
    def __init__(self):
        settings = load_settings(
            {
                "APP_ENV": "test", "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
                "PUBLIC_BASE_URL": PUBLIC, "ALLOWED_RETURN_URLS": RETURN_URL,
            }
        )
        self.store = MemoryMetadataStore()
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.requests, self.token_reply, self.token_status = [], dict(TOKEN_REPLY), 200
        transport = httpx.MockTransport(self.salesforce)
        adapters, oauth_adapters = AdapterRegistry(), AdapterRegistry()
        adapters.register("salesforce", real=lambda: SalesforceCRM(transport=transport))
        oauth_adapters.register("salesforce", real=lambda: SalesforceOAuth("cid", "csecret", transport=transport))
        self.client = create_app(
            settings, store=self.store, secrets=self.secrets,
            adapters=adapters, oauth_adapters=oauth_adapters,
        ).test_client()

    def salesforce(self, request):
        self.requests.append(request)
        if request.url.path == "/services/oauth2/token":
            return httpx.Response(self.token_status, json=self.token_reply)
        return httpx.Response(200, json=rows(CONTACT_ROW))

    def connect(self):
        started = self.client.post(
            "/v1/connections/session", headers=HEADERS,
            json={"connector": "salesforce", "returnUrl": RETURN_URL},
        )
        assert started.status_code == 200, started.get_json()
        query = parse_qs(urlsplit(started.get_json()["data"]["connectUrl"]).query)
        self.challenge = query["code_challenge"][0]
        back = self.client.get(
            "/v1/oauth/salesforce/callback", query_string={"code": "c", "state": query["state"][0]}
        )
        return redirected(back)["connectionId"]

    def read(self, connection_id):
        return self.client.post(
            f"/v1/connections/{connection_id}/actions/contact.list", headers=HEADERS, json={}
        )

    def age(self, connection_id, **changes):
        stored = run(self.secrets.get(connection_id))
        past = datetime.now(timezone.utc) - timedelta(minutes=1)
        run(self.secrets.save(connection_id, replace(stored, expires_at=past, **changes)))


def test_connect_uses_pkce_then_reads_from_the_instance():
    world = World()
    connection_id = world.connect()
    sent = form(world.requests[0])
    digest = hashlib.sha256(sent["code_verifier"].encode()).digest()
    assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == world.challenge
    [connection] = run(world.store.list_connections(OWNER))
    assert (connection.connector, connection.account_label) == ("salesforce", "acme.my.salesforce.com")
    reply = world.read(connection_id)
    assert reply.status_code == 200, reply.get_json()
    assert reply.get_json()["data"]["items"][0]["name"] == "Priya Example"
    assert world.requests[-1].url.host == "acme.my.salesforce.com"


def test_a_connect_that_returns_a_foreign_address_saves_nothing():
    world = World()
    world.token_reply = {**TOKEN_REPLY, "instance_url": "https://evil.example"}
    started = world.client.post(
        "/v1/connections/session", headers=HEADERS,
        json={"connector": "salesforce", "returnUrl": RETURN_URL},
    )
    state = parse_qs(urlsplit(started.get_json()["data"]["connectUrl"]).query)["state"][0]
    back = redirected(world.client.get("/v1/oauth/salesforce/callback", query_string={"code": "c", "state": state}))
    assert back["status"] == "error" and run(world.store.list_connections(OWNER)) == []


def test_refresh_updates_the_instance_address_the_next_read_uses():
    world = World()
    connection_id = world.connect()
    world.age(connection_id)
    world.token_reply = {"access_token": "00D-refreshed", "instance_url": MOVED}
    assert world.read(connection_id).status_code == 200
    assert run(world.secrets.get(connection_id)).instance_url == MOVED
    assert world.requests[-1].url.host == "acme.my.salesforce-setup.com"
    assert world.requests[-1].headers["authorization"] == "Bearer 00D-refreshed"


def test_a_rotated_refresh_token_is_the_one_used_next_time():
    world = World()
    connection_id = world.connect()
    for new in ("rotated-1", "rotated-2"):
        world.age(connection_id)
        world.token_reply = {"access_token": "00D-refreshed", "refresh_token": new}
        assert world.read(connection_id).status_code == 200
        assert run(world.secrets.get(connection_id)).refresh_token == new
    sent = [form(r) for r in world.requests if r.url.path == "/services/oauth2/token"]
    assert sent[-1]["refresh_token"] == "rotated-1"


def test_a_refused_refresh_needs_reconnect():
    world = World()
    connection_id = world.connect()
    world.age(connection_id)
    world.token_status, world.token_reply = 400, {"error": "invalid_grant", "error_description": "SECRET"}
    reply = world.read(connection_id)
    assert (reply.status_code, reply.get_json()["error"]["code"]) == (409, "NEEDS_RECONNECT")
    assert "SECRET" not in reply.get_data(as_text=True)


def test_the_catalog_lists_salesforce_as_oauth():
    listed = {c["id"]: c for c in World().client.get("/v1/connectors", headers=HEADERS).get_json()["data"]["connectors"]}
    assert (listed["salesforce"]["type"], listed["salesforce"]["auth"]) == ("crm", "oauth")


def test_salesforce_settings_and_default_registry():
    from connector_service.config.registry import adapters, oauth_adapters

    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"p:{'ab' * 32}",
            "SALESFORCE_CLIENT_ID": "id-1",
            "SALESFORCE_CLIENT_SECRET": "s3cret-sf",
        }
    )
    assert (settings.salesforce_client_id, settings.salesforce_client_secret) == ("id-1", "s3cret-sf")
    assert "s3cret-sf" not in repr(settings)
    assert adapters.has("salesforce", use_fake=False) and oauth_adapters.has("salesforce", use_fake=False)
