"""HubSpot through the real app: connect, read, refresh (A12). HubSpot is a stand-in."""

import base64
import hashlib
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx

from connector_service.adapters.crm.hubspot_crm import HubSpotCRM
from connector_service.adapters.crm.hubspot_oauth import HubSpotOAuth
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.tests.test_hubspot import CONTACT, INTROSPECT_REPLY, TOKEN_REPLY
from connector_service.tests.test_oauth_flow import (
    HEADERS, OWNER, PUBLIC, RETURN_URL, SECRET, redirected, run,
)


class World:
    def __init__(self, use_fake="false"):
        settings = load_settings(
            {
                "APP_ENV": "test", "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
                "USE_FAKE_ADAPTERS": use_fake, "PUBLIC_BASE_URL": PUBLIC,
                "ALLOWED_RETURN_URLS": RETURN_URL,
            }
        )
        self.store = MemoryMetadataStore()
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.hubspot_requests, self.token_reply, self.token_status = [], dict(TOKEN_REPLY), 200
        transport = httpx.MockTransport(self.hubspot)
        adapters, oauth_adapters = AdapterRegistry(), AdapterRegistry()
        adapters.register("hubspot", real=lambda: HubSpotCRM(transport=transport))
        oauth_adapters.register("hubspot", real=lambda: HubSpotOAuth("cid", "csecret", transport=transport))
        self.client = create_app(
            settings, store=self.store, secrets=self.secrets,
            adapters=adapters, oauth_adapters=oauth_adapters,
        ).test_client()

    def hubspot(self, request):
        self.hubspot_requests.append(request)
        if request.url.path == "/oauth/v3/token":
            return httpx.Response(self.token_status, json=self.token_reply)
        if request.url.path.endswith("/introspect"):
            return httpx.Response(200, json=INTROSPECT_REPLY)
        return httpx.Response(200, json={"results": [CONTACT]})

    def connect(self):
        started = self.client.post(
            "/v1/connections/session", headers=HEADERS,
            json={"connector": "hubspot", "returnUrl": RETURN_URL},
        )
        assert started.status_code == 200, started.get_json()
        url = urlsplit(started.get_json()["data"]["connectUrl"])
        assert url.netloc == "app.hubspot.com"
        state = parse_qs(url.query)["state"][0]
        back = self.client.get("/v1/oauth/hubspot/callback", query_string={"code": "c", "state": state})
        return redirected(back)["connectionId"]

    def read(self, connection_id, action="contact.list", payload=None):
        return self.client.post(
            f"/v1/connections/{connection_id}/actions/{action}", headers=HEADERS, json=payload or {}
        )


def test_connect_then_read_a_contact_list():
    world = World()
    connection_id = world.connect()
    [connection] = run(world.store.list_connections(OWNER))
    assert (connection.connector, connection.account_label) == ("hubspot", "acme-test.example")
    reply = world.read(connection_id)
    assert reply.status_code == 200, reply.get_json()
    [contact] = reply.get_json()["data"]["items"]
    assert (contact["name"], contact["company_id"]) == ("Priya Example", "9001")
    assert world.hubspot_requests[-1].headers["authorization"] == "Bearer pat-na1-SECRET-access-token"


def test_an_expired_access_token_is_refreshed_before_the_read():
    world = World()
    connection_id = world.connect()
    stale = run(world.secrets.get(connection_id))
    from dataclasses import replace
    run(world.secrets.save(connection_id, replace(stale, expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))))
    world.token_reply = {**TOKEN_REPLY, "access_token": "pat-refreshed"}
    assert world.read(connection_id).status_code == 200
    assert world.hubspot_requests[-1].headers["authorization"] == "Bearer pat-refreshed"
    assert run(world.secrets.get(connection_id)).access_token == "pat-refreshed"


def test_a_refused_refresh_needs_reconnect_and_marks_the_connection():
    world = World()
    connection_id = world.connect()
    stale = run(world.secrets.get(connection_id))
    from dataclasses import replace
    run(world.secrets.save(connection_id, replace(stale, expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))))
    world.token_status, world.token_reply = 400, {"error": "invalid_grant", "message": "SECRET"}
    reply = world.read(connection_id)
    assert (reply.status_code, reply.get_json()["error"]["code"]) == (409, "NEEDS_RECONNECT")
    assert "SECRET" not in reply.get_data(as_text=True)
    [connection] = run(world.store.list_connections(OWNER))
    assert connection.status == "needs_attention"


def test_the_catalog_lists_hubspot_as_oauth_with_five_read_actions():
    world = World()
    listed = {c["id"]: c for c in world.client.get("/v1/connectors", headers=HEADERS).get_json()["data"]["connectors"]}
    assert (listed["hubspot"]["type"], listed["hubspot"]["auth"]) == ("crm", "oauth")
    assert len(listed["hubspot"]["actions"]) == 5


def test_hubspot_settings_are_read_from_the_environment():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"p:{'ab' * 32}",
            "HUBSPOT_CLIENT_ID": "id-1",
            "HUBSPOT_CLIENT_SECRET": "s3cret-hs",
        }
    )
    assert (settings.hubspot_client_id, settings.hubspot_client_secret) == ("id-1", "s3cret-hs")
    assert "s3cret-hs" not in repr(settings)


def test_the_default_registry_has_real_hubspot_adapters():
    from connector_service.config.registry import adapters, oauth_adapters

    assert adapters.has("hubspot", use_fake=False) and adapters.has("hubspot", use_fake=True)
    assert oauth_adapters.has("hubspot", use_fake=False)
