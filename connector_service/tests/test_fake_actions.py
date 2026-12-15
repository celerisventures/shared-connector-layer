"""The six chat and HR actions in fake mode, through the real app."""

import base64
import hashlib

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.settings import load_settings

SECRET = "product-secret-for-tests"
MEMRY = "memry-secret-for-tests"
HEADERS = {
    "Authorization": f"Bearer {SECRET}",
}


def make_client(use_fake="true"):
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": (
                f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()},"
                f"memry:{hashlib.sha256(MEMRY.encode()).hexdigest()}"
            ),
            "USE_FAKE_ADAPTERS": use_fake,
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    return create_app(settings, store=store, secrets=secrets).test_client()


@pytest.fixture
def client():
    return make_client()


def connect(client, connector, headers=HEADERS):
    response = client.post("/v1/connections/fake", headers=headers, json={"connector": connector})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


WRITE_ACTIONS = {"message.send", "email.send", "email.reply"}


def run(client, connector, action, payload=None):
    connection_id = connect(client, connector)["id"]
    headers = dict(HEADERS)
    if action in WRITE_ACTIONS:
        headers["Idempotency-Key"] = f"key-{connector}-{action}"
    return client.post(
        f"/v1/connections/{connection_id}/actions/{action}", headers=headers, json=payload or {}
    )


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def assert_error(response, status, code):
    assert (response.status_code, response.get_json()["error"]["code"]) == (status, code)


# fake connections and the connection list


def test_a_fake_connection_says_it_is_fake(client):
    made = connect(client, "slack")
    assert set(made) == {"id", "connector", "status", "account_label", "created_at", "reference"}
    assert (made["connector"], made["status"]) == ("slack", "connected")
    assert "fake" in made["account_label"].lower()


def test_list_shows_this_products_connections_only(client):
    slack = connect(client, "slack")
    hubspot = connect(client, "hubspot")
    connect(client, "slack", {"Authorization": f"Bearer {MEMRY}"})
    listed = data(client.get("/v1/connections", headers=HEADERS))
    assert listed == {"connections": [slack, hubspot]}


def test_connection_routes_need_the_product_secret(client):
    assert client.get("/v1/connections").status_code == 401
    assert client.post("/v1/connections/fake", json={"connector": "slack"}).status_code == 401


def test_fake_connections_are_refused_outside_fake_mode():
    response = make_client(use_fake="false").post(
        "/v1/connections/fake", headers=HEADERS, json={"connector": "slack"}
    )
    assert_error(response, 404, "NOT_FOUND")


@pytest.mark.parametrize(
    "body, status, code",
    [
        ({}, 400, "INVALID_INPUT"),
        ({"connector": 5}, 400, "INVALID_INPUT"),
        ({"connector": "trello"}, 404, "NOT_FOUND"),
    ],
)
def test_fake_connection_needs_a_known_connector(client, body, status, code):
    assert_error(client.post("/v1/connections/fake", headers=HEADERS, json=body), status, code)


# chat


def test_message_send(client):
    sent = data(run(client, "slack", "message.send", {"target": "FAKE-C1", "text": "hello"}))
    assert sent["channel_id"] == "FAKE-C1"
    assert sent["message_id"].startswith("FAKE-")
    assert sent["sent_at"]


def test_message_send_to_an_unknown_channel_is_not_found(client):
    response = run(client, "slack", "message.send", {"target": "nope", "text": "hello"})
    assert_error(response, 404, "NOT_FOUND")


def test_channel_list_pages_without_repeating(client):
    first = data(run(client, "slack", "channel.list", {"limit": 2}))
    second = data(
        run(client, "slack", "channel.list", {"limit": 2, "pageToken": first["next_page_token"]})
    )
    ids = [channel["id"] for channel in first["channels"] + second["channels"]]
    assert len(first["channels"]) == 2
    assert len(ids) == len(set(ids)) == 3
    assert second["next_page_token"] is None


def test_user_find_by_email(client):
    user = data(run(client, "slack", "user.findByEmail", {"email": "ASHA@example.com"}))
    assert user == {"id": "FAKE-U1", "name": "Asha Example", "email": "asha@example.com"}
    response = run(client, "slack", "user.findByEmail", {"email": "nobody@example.com"})
    assert_error(response, 404, "NOT_FOUND")


# input checks


@pytest.mark.parametrize(
    "connector, action, payload",
    [
        ("slack", "message.send", {"text": "hello"}),
        ("slack", "message.send", {"target": "FAKE-C1"}),
        ("slack", "message.send", {"target": "FAKE-C1", "text": "   "}),
        ("slack", "message.send", {"target": "FAKE-C1", "text": 5}),
        ("slack", "user.findByEmail", {}),
        ("slack", "channel.list", {"limit": 0}),
        ("slack", "channel.list", {"limit": "ten"}),
        ("slack", "channel.list", {"limit": True}),
        ("slack", "channel.list", {"limit": 1001}),
        ("slack", "channel.list", {"pageToken": "abc"}),
    ],
)
def test_missing_or_bad_input_is_invalid(client, connector, action, payload):
    assert_error(run(client, connector, action, payload), 400, "INVALID_INPUT")


def test_an_action_of_another_tool_is_not_found(client):
    assert_error(run(client, "hubspot", "message.send"), 404, "NOT_FOUND")


# removed tools


@pytest.mark.parametrize("connector", ["keka", "darwinbox"])
def test_a_removed_tool_is_unknown(client, connector):
    from connector_service.config.registry import CONNECTORS

    assert connector not in CONNECTORS
    listed = data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    assert connector not in [c["id"] for c in listed]
    response = client.post("/v1/connections/fake", headers=HEADERS, json={"connector": connector})
    assert_error(response, 404, "NOT_FOUND")
