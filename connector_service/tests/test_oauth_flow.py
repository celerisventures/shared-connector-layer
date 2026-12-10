"""Connecting an account through the real app, with a stand-in provider."""

import asyncio
import base64
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

run = asyncio.run
SECRET = "product-secret-for-tests"
MEMRY_SECRET = "memry-secret-for-tests"
HEADERS = {
    "Authorization": f"Bearer {SECRET}",
}
OWNER = Scope("voicelink")
RETURN_URL = "https://product.example/done?tab=apps"
PUBLIC = "https://tunnel.example"
CALLBACK = "/v1/oauth/slack/callback"


class Clock:
    def __init__(self):
        self.now = datetime.now(timezone.utc)

    def __call__(self):
        return self.now


class StubOAuth(OAuthService):
    uses_pkce = False

    def __init__(self):
        self.exchanged, self.refreshed = [], []
        self.exchange_error = self.refresh_error = None
        self.credential = OAuthCredential(access_token="xoxb-first", scopes=("chat:write",))

    def authorization_url(self, state, redirect_uri, code_challenge):
        self.asked = (state, redirect_uri, code_challenge)
        return f"https://provider.example/authorize?state={state}"

    async def exchange_code(self, code, redirect_uri, code_verifier):
        self.exchanged.append((code, redirect_uri, code_verifier))
        if self.exchange_error:
            raise self.exchange_error
        return self.credential, "Test workspace"

    async def refresh(self, credential):
        self.refreshed.append(credential.refresh_token)
        await asyncio.sleep(0.05)
        if self.refresh_error:
            raise self.refresh_error
        later = datetime.now(timezone.utc) + timedelta(hours=1)
        return OAuthCredential(access_token="xoxb-second", expires_at=later)

    async def revoke(self, credential):
        pass


class World:
    def __init__(self, use_fake="false", public=PUBLIC):
        settings = load_settings(
            {
                "APP_ENV": "test", "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
                "USE_FAKE_ADAPTERS": use_fake,
                "PUBLIC_BASE_URL": public,
                "ALLOWED_RETURN_URLS": RETURN_URL,
            }
        )
        self.clock = Clock()
        self.store = MemoryMetadataStore(now=self.clock)
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.oauth = StubOAuth()
        oauth_adapters = AdapterRegistry()
        oauth_adapters.register("slack", real=lambda: self.oauth)
        self.client = create_app(
            settings, store=self.store, secrets=self.secrets, oauth_adapters=oauth_adapters
        ).test_client()

    def session(self, connector="slack", return_url=RETURN_URL):
        return self.client.post(
            "/v1/connections/session",
            headers=HEADERS,
            json={"connector": connector, "returnUrl": return_url},
        )

    def start(self):
        response = self.session()
        assert response.status_code == 200, response.get_json()
        url = response.get_json()["data"]["connectUrl"]
        return parse_qs(urlsplit(url).query)["state"][0]

    def callback(self, **query):
        # No product secret: the provider sends the browser here.
        return self.client.get(CALLBACK, query_string=query)

    def connections(self):
        return run(self.store.list_connections(OWNER))


def redirected(response):
    assert response.status_code == 302, response.get_json()
    url = urlsplit(response.headers["Location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == "https://product.example/done"
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert query.pop("tab") == "apps"  # the return URL keeps its own query
    return query


def assert_error(response, status, code):
    assert (response.status_code, response.get_json()["error"]["code"]) == (status, code)


@pytest.fixture
def world():
    return World()


# connecting


def test_full_connect(world):
    state = world.start()
    assert world.oauth.asked == (state, PUBLIC + CALLBACK, None)

    response = world.callback(code="the-code", state=state)

    [connection] = world.connections()
    assert redirected(response) == {"status": "connected", "connectionId": connection.id}
    assert (connection.connector, connection.status) == ("slack", "connected")
    assert connection.account_label == "Test workspace"
    assert world.oauth.exchanged == [("the-code", PUBLIC + CALLBACK, None)]
    assert run(world.secrets.get(connection.id)) == world.oauth.credential
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_pkce_is_used_when_the_provider_asks_for_it(world):
    world.oauth.uses_pkce = True
    state = world.start()
    challenge = world.oauth.asked[2]
    world.callback(code="c", state=state)
    verifier = world.oauth.exchanged[0][2]
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert challenge == expected.decode().rstrip("=")


def test_each_session_gets_its_own_state(world):
    assert world.start() != world.start()


def test_state_works_once(world):
    state = world.start()
    world.callback(code="c", state=state)
    assert_error(world.callback(code="c", state=state), 400, "INVALID_INPUT")
    assert len(world.connections()) == 1


def test_expired_state_is_refused(world):
    state = world.start()
    world.clock.now += timedelta(minutes=10)
    assert_error(world.callback(code="c", state=state), 400, "INVALID_INPUT")
    assert world.connections() == []


@pytest.mark.parametrize("query", [{}, {"code": "c"}, {"code": "c", "state": "made-up"}])
def test_callback_without_a_known_state_is_refused(world, query):
    assert_error(world.callback(**query), 400, "INVALID_INPUT")
    assert world.oauth.exchanged == []


def test_state_cannot_be_used_for_another_connector(world):
    state = world.start()
    response = world.client.get("/v1/oauth/gmail/callback", query_string={"code": "c", "state": state})
    assert_error(response, 400, "INVALID_INPUT")


@pytest.mark.parametrize(
    "return_url",
    [
        "https://evil.example/done",
        "https://product.example/done",
        RETURN_URL + "&next=https://evil.example",
        "https://product.example.evil.example/done?tab=apps",
    ],
)
def test_unlisted_return_url_is_refused(world, return_url):
    assert_error(world.session(return_url=return_url), 400, "INVALID_INPUT")


@pytest.mark.parametrize("body", [{}, {"connector": "slack"}, {"returnUrl": RETURN_URL}])
def test_session_needs_connector_and_return_url(world, body):
    response = world.client.post("/v1/connections/session", headers=HEADERS, json=body)
    assert_error(response, 400, "INVALID_INPUT")


def test_session_needs_the_product_secret(world):
    assert world.client.post("/v1/connections/session", json={}).status_code == 401


def test_connector_without_oauth_is_not_found(world):
    assert_error(world.session(connector="keka"), 404, "NOT_FOUND")


def test_no_real_sign_in_while_fakes_are_on():
    assert_error(World(use_fake="true").session(), 404, "NOT_FOUND")


def test_session_without_a_public_address_fails():
    assert_error(World(public="").session(), 500, "INTERNAL_ERROR")


def test_refusal_at_the_provider_goes_back_to_the_product(world):
    state = world.start()
    response = world.callback(error="access_denied", state=state)
    assert redirected(response) == {"status": "error", "error": "access_denied"}
    assert world.connections() == []


def test_other_provider_errors_are_not_passed_through(world):
    state = world.start()
    response = world.callback(error="<script>", state=state)
    assert redirected(response) == {"status": "error", "error": "failed"}


def test_failed_exchange_goes_back_with_the_error_code(world):
    world.oauth.exchange_error = ConnectorError("PROVIDER_ERROR", "Slack did not answer")
    response = world.callback(code="c", state=world.start())
    assert redirected(response) == {"status": "error", "error": "PROVIDER_ERROR"}
    assert world.connections() == []


def test_sign_in_code_and_state_are_kept_out_of_the_server_log(world, caplog):
    with caplog.at_level(logging.INFO, logger="werkzeug"):
        logging.getLogger("werkzeug").info(
            '%s - - [%s] "%s" %s %s', "127.0.0.1", "now",
            f"GET {CALLBACK}?code=SECRET-CODE&state=SECRET-STATE HTTP/1.1", "302", "-",
        )
    assert CALLBACK in caplog.text
    assert "SECRET" not in caplog.text


@pytest.mark.parametrize("query", ['code=A"SECRET', "code=a b SECRET", "state=x?SECRET"])
def test_odd_characters_in_the_query_do_not_leak_into_the_log(world, caplog, query):
    # The server decodes some characters before it logs the request line.
    with caplog.at_level(logging.INFO, logger="werkzeug"):
        logging.getLogger("werkzeug").info('"%s" %s', f"GET {CALLBACK}?{query} HTTP/1.1", "400")
    assert f'GET {CALLBACK} HTTP/1.1" 400' in caplog.text
    assert "SECRET" not in caplog.text


# refresh


def expiring_connection(world, refresh_token="refresh-1", expires_in=-5):
    async def make():
        connection = await world.store.create_connection(OWNER, "slack", "Test workspace")
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        await world.secrets.save(
            connection.id,
            OAuthCredential("xoxb-first", refresh_token, expires_at, ("chat:write",)),
        )
        return connection

    return run(make())


def fresh(world, connection):
    from connector_service.application.credentials import get_credential

    registry = AdapterRegistry()
    registry.register("slack", real=lambda: world.oauth)
    return get_credential(
        store=world.store, secrets=world.secrets, oauth_adapters=registry, connection=connection
    )


@pytest.mark.parametrize("expires_in", [-5, 30])
def test_expired_or_nearly_expired_token_is_refreshed_and_saved(world, expires_in):
    connection = expiring_connection(world, expires_in=expires_in)
    credential = run(fresh(world, connection))
    assert credential.access_token == "xoxb-second"
    # What the provider left out is kept.
    assert (credential.refresh_token, credential.scopes) == ("refresh-1", ("chat:write",))
    assert run(world.secrets.get(connection.id)) == credential


def test_token_with_time_left_is_not_refreshed(world):
    connection = expiring_connection(world, expires_in=3600)
    assert run(fresh(world, connection)).access_token == "xoxb-first"
    assert world.oauth.refreshed == []


def test_two_requests_together_refresh_once(world):
    connection = expiring_connection(world)

    async def both():
        return await asyncio.gather(fresh(world, connection), fresh(world, connection))

    assert [c.access_token for c in run(both())] == ["xoxb-second"] * 2
    assert world.oauth.refreshed == ["refresh-1"]


def assert_needs_reconnect(world, connection):
    with pytest.raises(ConnectorError) as caught:
        run(fresh(world, connection))
    assert caught.value.code == "NEEDS_RECONNECT"
    assert run(world.store.get_connection(OWNER, connection.id)).status == "needs_attention"


def test_refused_refresh_needs_reconnect_and_is_tried_once(world):
    world.oauth.refresh_error = ConnectorError("NEEDS_RECONNECT", "Reconnect")
    connection = expiring_connection(world)

    async def both():
        return await asyncio.gather(
            fresh(world, connection), fresh(world, connection), return_exceptions=True
        )

    assert [error.code for error in run(both())] == ["NEEDS_RECONNECT"] * 2
    assert len(world.oauth.refreshed) == 1
    assert run(world.store.get_connection(OWNER, connection.id)).status == "needs_attention"


def test_expired_token_without_a_refresh_token_needs_reconnect(world):
    assert_needs_reconnect(world, expiring_connection(world, refresh_token=None))


def test_temporary_refresh_failure_leaves_the_connection_usable(world):
    world.oauth.refresh_error = ConnectorError("PROVIDER_ERROR", "Busy", retryable=True)
    connection = expiring_connection(world)
    with pytest.raises(ConnectorError):
        run(fresh(world, connection))
    assert run(world.store.get_connection(OWNER, connection.id)).status == "connected"
    world.oauth.refresh_error = None
    assert run(fresh(world, connection)).access_token == "xoxb-second"  # lock was released


def test_action_that_finds_a_dead_token_marks_the_connection(world):
    from connector_service.application.actions import ActionRegistry
    from connector_service.application.run_action import run_action

    async def handler(adapter, credential, payload):
        raise ConnectorError("NEEDS_RECONNECT", "Token revoked")

    actions = ActionRegistry()
    actions.register_action("slack", "channel.list", handler, required=[], writes=False)
    adapters = AdapterRegistry()
    adapters.register("slack", real=lambda: None)
    connection = expiring_connection(world, expires_in=3600)

    with pytest.raises(ConnectorError):
        run(
            run_action(
                store=world.store, secrets=world.secrets, adapters=adapters,
                oauth_adapters=AdapterRegistry(), actions=actions, use_fake=False,
                scope=OWNER, connection_id=connection.id, action_name="channel.list", payload={},
            )
        )
    assert run(world.store.get_connection(OWNER, connection.id)).status == "needs_attention"


# the product's reference


def test_reference_from_the_session_is_returned_with_the_connection(world):
    response = world.client.post(
        "/v1/connections/session",
        headers=HEADERS,
        json={"connector": "slack", "returnUrl": RETURN_URL, "reference": "customer-1"},
    )
    url = response.get_json()["data"]["connectUrl"]
    world.callback(code="c", state=parse_qs(urlsplit(url).query)["state"][0])

    [listed] = world.client.get("/v1/connections", headers=HEADERS).get_json()["data"]["connections"]
    assert listed["reference"] == "customer-1"


def test_reference_is_optional(world):
    world.callback(code="c", state=world.start())
    [listed] = world.client.get("/v1/connections", headers=HEADERS).get_json()["data"]["connections"]
    assert listed["reference"] is None


@pytest.mark.parametrize("reference", [7, ["a"], "", "x" * 129])
def test_bad_reference_is_refused(world, reference):
    response = world.client.post(
        "/v1/connections/session",
        headers=HEADERS,
        json={"connector": "slack", "returnUrl": RETURN_URL, "reference": reference},
    )
    assert_error(response, 400, "INVALID_INPUT")


def test_the_providers_account_id_is_kept_on_the_connection(world):
    world.oauth.credential = OAuthCredential(access_token="t", account_id="T9")
    world.callback(code="c", state=world.start())
    [connection] = world.connections()
    assert connection.account_id == "T9"
