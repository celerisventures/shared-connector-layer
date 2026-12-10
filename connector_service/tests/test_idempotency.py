"""Idempotency-Key on write actions (plan 3.4)."""

import asyncio
import base64
import hashlib

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.application.actions import ActionRegistry
from connector_service.application.run_action import run_action
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.chat import SentMessage
from connector_service.core.connections import Scope
from connector_service.core.credentials import KeyCredential
from connector_service.core.errors import ConnectorError
from datetime import datetime, timezone

SECRET = "product-secret-for-tests"
HEADERS = {
    "Authorization": f"Bearer {SECRET}",
}
OWNER = Scope("voicelink")
NOW = datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc)
run = asyncio.run


def make_world():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    client = create_app(settings, store=store, secrets=secrets).test_client()
    return client, store, secrets


def connect(client):
    response = client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "slack"})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]["id"]


def send(client, connection_id, body=None, key="k1", headers=None):
    headers = dict(HEADERS if headers is None else headers)
    if key is not None:
        headers["Idempotency-Key"] = key
    elif "Idempotency-Key" in headers:
        del headers["Idempotency-Key"]
    return client.post(
        f"/v1/connections/{connection_id}/actions/message.send",
        headers=headers,
        json=body or {"target": "FAKE-C1", "text": "hello"},
    )


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def assert_error(response, status, code):
    assert (response.status_code, response.get_json()["error"]["code"]) == (status, code)


def test_write_without_idempotency_key_is_invalid():
    client, _, _ = make_world()
    connection_id = connect(client)
    assert_error(send(client, connection_id, key=None), 400, "INVALID_INPUT")


def test_same_key_same_request_returns_the_saved_result_without_sending_again():
    calls = []

    async def counting_send(adapter, credential, payload):
        calls.append(payload["text"])
        return SentMessage(f"m-{len(calls)}", payload["target"], NOW)

    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    actions = ActionRegistry()
    actions.register_action(
        "slack", "message.send", counting_send, required=["target", "text"], writes=True
    )
    adapters = AdapterRegistry()
    adapters.register("slack", fake=lambda: object())
    client = create_app(
        settings, store=store, secrets=secrets, actions=actions, adapters=adapters
    ).test_client()

    connection = data(
        client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "slack"})
    )
    first = data(send(client, connection["id"], key="same"))
    second = data(send(client, connection["id"], key="same"))
    assert first == second
    assert calls == ["hello"]


def test_same_key_different_request_is_a_conflict():
    client, _, _ = make_world()
    connection_id = connect(client)
    data(send(client, connection_id, {"target": "FAKE-C1", "text": "one"}, key="k1"))
    assert_error(
        send(client, connection_id, {"target": "FAKE-C1", "text": "two"}, key="k1"),
        409,
        "IDEMPOTENCY_CONFLICT",
    )


def test_outcome_unknown_is_remembered_and_not_sent_again():
    calls = []

    async def once_then_unknown(adapter, credential, payload):
        calls.append(1)
        raise ConnectorError("OUTCOME_UNKNOWN", "May have been sent")

    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    actions = ActionRegistry()
    actions.register_action(
        "slack", "message.send", once_then_unknown, required=["target", "text"], writes=True
    )
    adapters = AdapterRegistry()
    adapters.register("slack", fake=lambda: object())
    client = create_app(
        settings, store=store, secrets=secrets, actions=actions, adapters=adapters
    ).test_client()
    connection = data(
        client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "slack"})
    )
    assert_error(send(client, connection["id"], key="u1"), 502, "OUTCOME_UNKNOWN")
    assert_error(send(client, connection["id"], key="u1"), 502, "OUTCOME_UNKNOWN")
    assert len(calls) == 1


def test_two_identical_requests_at_once_only_one_runs():
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def slow_send(adapter, credential, payload):
        calls.append(payload)
        started.set()
        await release.wait()
        return SentMessage("m1", payload["target"], NOW)

    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    connection = run(store.create_connection(OWNER, "slack", "Fake"))
    run(secrets.save(connection.id, KeyCredential({"fake": "true"})))

    actions = ActionRegistry()
    actions.register_action(
        "slack", "message.send", slow_send, required=["target", "text"], writes=True
    )
    adapters = AdapterRegistry()
    adapters.register("slack", fake=lambda: object())
    oauth = AdapterRegistry()
    payload = {"target": "FAKE-C1", "text": "hello"}

    async def once():
        return await run_action(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            actions=actions,
            use_fake=True,
            scope=OWNER,
            connection_id=connection.id,
            action_name="message.send",
            payload=payload,
            idempotency_key="race",
        )

    async def race():
        first = asyncio.create_task(once())
        await started.wait()
        second = asyncio.create_task(once())
        # Give the second task time to reserve and see "running".
        await asyncio.sleep(0.05)
        release.set()
        return await asyncio.gather(first, second, return_exceptions=True)

    first, second = run(race())
    assert not isinstance(first, BaseException)
    assert isinstance(second, ConnectorError)
    assert second.code == "REQUEST_IN_PROGRESS"
    assert len(calls) == 1

    # After the first finished, the same key returns the saved result.
    again = run(
        run_action(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            actions=actions,
            use_fake=True,
            scope=OWNER,
            connection_id=connection.id,
            action_name="message.send",
            payload=payload,
            idempotency_key="race",
        )
    )
    assert again["message_id"] == "m1"
    assert len(calls) == 1


def test_read_actions_do_not_need_an_idempotency_key():
    client, _, _ = make_world()
    connection_id = connect(client)
    response = client.post(
        f"/v1/connections/{connection_id}/actions/channel.list",
        headers=HEADERS,
        json={},
    )
    assert response.status_code == 200
