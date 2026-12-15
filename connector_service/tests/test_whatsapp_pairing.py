"""WhatsApp pairing sessions. Two made-up products, no live bridge."""

import asyncio
import base64
import hashlib

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.whatsapp.fake_whatsapp import FakeWhatsApp
from connector_service.app import create_app
from connector_service.application.bridge_login import finish_open_pairings
from connector_service.application.connection_health import check_connection
from connector_service.ports.bridge_login_service import FinishedPairing
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential

ACME = "acme-secret-for-tests"
OTHER = "other-secret-for-tests"
RETURN_URL = "https://product.example/done"
PHONE = "919800000000"
OTHER_PHONE = "919800000001"


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def make_client(*, use_fake="true", **extra):
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"acme:{_digest(ACME)},other:{_digest(OTHER)}",
            "USE_FAKE_ADAPTERS": use_fake,
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "ALLOWED_RETURN_URLS": RETURN_URL,
            "SLACK_CLIENT_ID": "slack-id",
            "SLACK_CLIENT_SECRET": "slack-secret",
            **extra,
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    client = create_app(settings, store=store, secrets=secrets).test_client()
    return client, store


def headers(secret=ACME):
    return {"Authorization": f"Bearer {secret}"}


def session(client, phone=PHONE, secret=ACME, **extra):
    body = {"connector": "whatsapp", "returnUrl": RETURN_URL, "phone": phone, **extra}
    return client.post("/v1/connections/session", headers=headers(secret), json=body)


def test_a_valid_phone_returns_a_pairing_code_and_a_connected_row():
    client, store = make_client()
    response = session(client, reference="tenant-opaque")
    assert response.status_code == 200, response.get_json()
    body = response.get_json()["data"]
    assert set(body) == {"connectionId", "pairingCode"}
    assert body["pairingCode"] == "FAKE-CODE"
    listed = client.get("/v1/connections", headers=headers()).get_json()["data"]["connections"]
    assert len(listed) == 1
    assert listed[0]["id"] == body["connectionId"]
    assert (listed[0]["status"], listed[0]["account_label"], listed[0]["reference"]) == (
        "connected",
        PHONE,
        "tenant-opaque",
    )
    connection = asyncio.run(store.get_connection(Scope("acme"), body["connectionId"]))
    assert connection.account_id == "fake-login"


def test_a_short_phone_is_invalid():
    client, _ = make_client()
    response = session(client, phone="123")
    assert (response.status_code, response.get_json()["error"]["code"]) == (400, "INVALID_INPUT")


def test_the_same_phone_cannot_be_paired_twice_for_one_product():
    client, _ = make_client()
    assert session(client).status_code == 200
    again = session(client)
    assert (again.status_code, again.get_json()["error"]["code"]) == (403, "FORBIDDEN")


def test_another_product_can_pair_the_same_phone():
    client, _ = make_client()
    assert session(client).status_code == 200
    other = session(client, secret=OTHER)
    assert other.status_code == 200, other.get_json()
    assert other.get_json()["data"]["pairingCode"] == "FAKE-CODE"
    listed = client.get("/v1/connections", headers=headers(OTHER)).get_json()["data"]["connections"]
    assert len(listed) == 1
    assert listed[0]["account_label"] == PHONE


def test_a_second_number_for_the_same_product_is_allowed():
    client, _ = make_client()
    assert session(client).status_code == 200
    second = session(client, phone=OTHER_PHONE)
    assert second.status_code == 200, second.get_json()
    listed = client.get("/v1/connections", headers=headers()).get_json()["data"]["connections"]
    assert sorted(row["account_label"] for row in listed) == [PHONE, OTHER_PHONE]


def _resolver(store):
    return EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())


def test_disconnect_logs_out_only_that_login():
    FakeWhatsApp.logouts.clear()
    FakeWhatsApp.fail_logout = False
    client, store = make_client()
    secrets = _resolver(store)

    async def seed():
        first = await store.create_connection(
            Scope("acme"), "whatsapp", PHONE, account_id="login-a"
        )
        second = await store.create_connection(
            Scope("acme"), "whatsapp", OTHER_PHONE, account_id="login-b"
        )
        await secrets.save(first.id, OAuthCredential("fake-whatsapp-token", account_id="login-a"))
        await secrets.save(second.id, OAuthCredential("fake-whatsapp-token", account_id="login-b"))
        return first.id, second.id

    first_id, second_id = asyncio.run(seed())
    response = client.delete(f"/v1/connections/{first_id}", headers=headers())
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["data"]["revoked"] is True
    assert FakeWhatsApp.logouts == ["login-a"]
    assert asyncio.run(store.get_secret(first_id)) is None
    second = asyncio.run(store.get_connection(Scope("acme"), second_id))
    assert second.status == "connected"


def test_a_logout_failure_still_forgets_the_local_credential():
    FakeWhatsApp.logouts.clear()
    FakeWhatsApp.fail_logout = True
    try:
        client, store = make_client()
        secrets = _resolver(store)

        async def seed():
            connection = await store.create_connection(
                Scope("acme"), "whatsapp", PHONE, account_id="login-a"
            )
            await secrets.save(
                connection.id, OAuthCredential("fake-whatsapp-token", account_id="login-a")
            )
            return connection.id

        connection_id = asyncio.run(seed())
        response = client.delete(f"/v1/connections/{connection_id}", headers=headers())
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["data"]["revoked"] is False
        assert asyncio.run(store.get_secret(connection_id)) is None
        assert FakeWhatsApp.logouts == []
    finally:
        FakeWhatsApp.fail_logout = False
        FakeWhatsApp.logouts.clear()


class _LoginStatus:
    def __init__(self, value: str):
        self.value = value
        self.seen: list[str] = []

    async def login_status(self, login_id: str) -> str:
        self.seen.append(login_id)
        return self.value


def test_health_marks_a_logged_out_number_and_leaves_pending_alone():
    client, store = make_client(use_fake="false")
    del client
    secrets = _resolver(store)

    async def seed():
        logged_out = await store.create_connection(
            Scope("acme"), "whatsapp", PHONE, account_id="login-a"
        )
        pending = await store.create_connection(
            Scope("acme"), "whatsapp", OTHER_PHONE, account_id="login-b"
        )
        for connection in (logged_out, pending):
            await secrets.save(
                connection.id, OAuthCredential("bridge-login", account_id=connection.account_id)
            )
        return logged_out.id, pending.id

    logged_out_id, pending_id = asyncio.run(seed())
    gone = _LoginStatus("logged_out")
    asyncio.run(
        check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=AdapterRegistry(),
            product_id="acme",
            connection_id=logged_out_id,
            use_fake=False,
            bridge_login=gone,
        )
    )
    waiting = _LoginStatus("pending")
    asyncio.run(
        check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=AdapterRegistry(),
            product_id="acme",
            connection_id=pending_id,
            use_fake=False,
            bridge_login=waiting,
        )
    )
    logged_out = asyncio.run(store.get_connection(Scope("acme"), logged_out_id))
    pending = asyncio.run(store.get_connection(Scope("acme"), pending_id))
    assert logged_out.status == "needs_attention"
    assert pending.status == "connected"
    assert gone.seen == ["login-a"]
    assert waiting.seen == ["login-b"]


def test_health_promotes_a_linked_number_and_leaves_an_unentered_code():
    client, store = make_client(use_fake="false")
    del client
    secrets = _resolver(store)

    async def seed():
        linked = await store.create_connection(
            Scope("acme"), "whatsapp", PHONE, account_id=PHONE
        )
        waiting = await store.create_connection(
            Scope("acme"), "whatsapp", OTHER_PHONE, account_id="login-b"
        )
        for connection in (linked, waiting):
            await store.set_connection_status(connection.id, "needs_attention", "pairing")
            await secrets.save(
                connection.id, OAuthCredential("bridge-login", account_id=connection.account_id)
            )
        return linked.id, waiting.id

    linked_id, waiting_id = asyncio.run(seed())
    asyncio.run(
        check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=AdapterRegistry(),
            product_id="acme",
            connection_id=linked_id,
            use_fake=False,
            bridge_login=_LoginStatus("connected"),
        )
    )
    asyncio.run(
        check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=AdapterRegistry(),
            product_id="acme",
            connection_id=waiting_id,
            use_fake=False,
            bridge_login=_LoginStatus("pending"),
        )
    )
    linked = asyncio.run(store.get_connection(Scope("acme"), linked_id))
    waiting = asyncio.run(store.get_connection(Scope("acme"), waiting_id))
    assert linked.status == "connected"
    assert waiting.status == "needs_attention"


class _Finished:
    def __init__(self, finished: FinishedPairing):
        self.finished = finished
        self.seen: tuple[str, str, str] | None = None

    async def wait_for_pairing(self, login_id: str, step_id: str, txn_id: str) -> FinishedPairing:
        self.seen = (login_id, step_id, txn_id)
        return self.finished


def test_a_finished_code_marks_the_connection_and_keeps_the_bridge_login_id():
    _, store = make_client(use_fake="false")

    async def seed():
        connection = await store.create_connection(
            Scope("acme"), "whatsapp", PHONE, account_id="login-a"
        )
        await store.set_connection_status(
            connection.id, "needs_attention", "pairing|fi.mau.whatsapp.login.code|txn-1"
        )
        return connection.id

    connection_id = asyncio.run(seed())
    bridge = _Finished(FinishedPairing("connected", PHONE))
    asyncio.run(finish_open_pairings(store, bridge))
    connection = asyncio.run(store.get_connection(Scope("acme"), connection_id))
    assert (connection.status, connection.account_id) == ("connected", PHONE)
    assert bridge.seen == ("login-a", "fi.mau.whatsapp.login.code", "txn-1")


def test_an_expired_code_releases_the_number():
    _, store = make_client(use_fake="false")

    async def seed():
        connection = await store.create_connection(
            Scope("acme"), "whatsapp", PHONE, account_id="login-a"
        )
        await store.set_connection_status(connection.id, "needs_attention", "pairing")
        return connection.id

    connection_id = asyncio.run(seed())
    bridge = _Finished(FinishedPairing("expired"))
    asyncio.run(finish_open_pairings(store, bridge))
    connection = asyncio.run(store.get_connection(Scope("acme"), connection_id))
    assert connection.status == "disconnected"
    assert bridge.seen == ("login-a", "fi.mau.whatsapp.login.code", "")


def test_slack_session_still_returns_connect_url():
    client, _ = make_client(use_fake="false")
    response = client.post(
        "/v1/connections/session",
        headers=headers(),
        json={"connector": "slack", "returnUrl": RETURN_URL},
    )
    assert response.status_code == 200, response.get_json()
    body = response.get_json()["data"]
    assert "connectUrl" in body
    assert body["connectUrl"].startswith("https://slack.com/oauth/v2/authorize?")
    assert "pairingCode" not in body
