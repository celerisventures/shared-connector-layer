"""The five email actions in fake mode, for gmail and outlook."""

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
HEADERS = {
    "Authorization": f"Bearer {SECRET}",
}


def make_client():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    return create_app(settings, store=store, secrets=secrets).test_client()


@pytest.fixture
def client():
    return make_client()


def connect(client, connector="gmail"):
    response = client.post("/v1/connections/fake", headers=HEADERS, json={"connector": connector})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


WRITE_ACTIONS = {"email.send", "email.reply"}


def run(client, action, payload=None, connector="gmail"):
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


@pytest.mark.parametrize("connector", ["gmail", "outlook"])
def test_fake_email_connection(client, connector):
    made = connect(client, connector)
    assert made["connector"] == connector
    assert made["status"] == "connected"
    assert "fake" in made["account_label"].lower()


def test_email_send(client):
    sent = data(
        run(
            client,
            "email.send",
            {
                "to": ["asha@example.com"],
                "cc": ["ravi@example.com"],
                "subject": "Hello",
                "text": "Hi there",
                "html": "<p>Hi there</p>",
            },
        )
    )
    assert sent["message_id"].startswith("FAKE-")
    assert sent["thread_id"].startswith("FAKE-T-")
    assert sent["sent_at"]


def test_email_reply_stays_in_the_same_thread(client):
    connection_id = connect(client)["id"]

    def action(name, payload):
        headers = dict(HEADERS)
        if name in WRITE_ACTIONS:
            headers["Idempotency-Key"] = f"reply-{name}-{payload.get('messageId', 'x')}"
        return data(
            client.post(
                f"/v1/connections/{connection_id}/actions/{name}",
                headers=headers,
                json=payload,
            )
        )

    original = action("email.get", {"messageId": "FAKE-M1"})
    replied = action(
        "email.reply",
        {"messageId": "FAKE-M1", "text": "Thanks", "replyAll": False},
    )
    assert replied["thread_id"] == original["thread_id"]
    assert replied["message_id"] != original["id"]


def test_email_get_and_unknown_message(client):
    message = data(run(client, "email.get", {"messageId": "FAKE-M2"}))
    assert message["id"] == "FAKE-M2"
    assert message["sender"] == "ravi@example.com"
    assert message["cc"] == ["ops@example.com"]
    assert message["unread"] is False
    assert_error(run(client, "email.get", {"messageId": "nope"}), 404, "NOT_FOUND")


def test_email_list_filters_and_pages(client):
    connection_id = connect(client)["id"]

    def listed(**payload):
        return data(
            client.post(
                f"/v1/connections/{connection_id}/actions/email.list",
                headers=HEADERS,
                json=payload,
            )
        )

    all_ids = [item["id"] for item in listed()["items"]]
    assert all_ids == ["FAKE-M1", "FAKE-M2", "FAKE-M3"]
    assert [item["id"] for item in listed(unread=True)["items"]] == ["FAKE-M1", "FAKE-M3"]
    assert [item["id"] for item in listed(sender="ravi@example.com")["items"]] == ["FAKE-M2"]
    assert [item["id"] for item in listed(subject="welcome")["items"]] == ["FAKE-M1"]
    assert [item["id"] for item in listed(after="2026-11-15T00:00:00Z")["items"]] == ["FAKE-M3"]

    first = listed(limit=2)
    second = listed(limit=2, pageToken=first["next_page_token"])
    ids = [item["id"] for item in first["items"] + second["items"]]
    assert len(first["items"]) == 2
    assert len(ids) == len(set(ids)) == 3
    assert second["next_page_token"] is None


def test_email_list_new_starts_empty_then_syncs(client):
    connection_id = connect(client)["id"]

    def list_new(**payload):
        return data(
            client.post(
                f"/v1/connections/{connection_id}/actions/email.listNew",
                headers=HEADERS,
                json=payload,
            )
        )

    start = list_new()
    assert start["messages"] == []
    assert start["deleted_ids"] == []
    assert start["next_cursor"] == "FAKE-CUR-1"

    page = list_new(cursor="FAKE-CUR-1")
    assert [message["id"] for message in page["messages"]] == ["FAKE-M-NEW"]
    assert page["next_cursor"] == "FAKE-CUR-1"

    assert_error(
        client.post(
            f"/v1/connections/{connection_id}/actions/email.listNew",
            headers=HEADERS,
            json={"cursor": "expired"},
        ),
        409,
        "CURSOR_EXPIRED",
    )


@pytest.mark.parametrize(
    "action, payload",
    [
        ("email.send", {"subject": "Hi", "text": "body"}),
        ("email.send", {"to": [], "subject": "Hi", "text": "body"}),
        ("email.send", {"to": ["  "], "subject": "Hi", "text": "body"}),
        ("email.send", {"to": "asha@example.com", "subject": "Hi", "text": "body"}),
        ("email.send", {"to": ["asha@example.com"], "text": "body"}),
        ("email.send", {"to": ["asha@example.com"], "subject": "Hi"}),
        ("email.send", {"to": ["asha@example.com"], "subject": "Hi", "text": "   "}),
        ("email.send", {"to": ["asha@example.com"], "subject": "Hi", "text": "body", "html": 1}),
        ("email.send", {"to": ["asha@example.com"], "subject": "Hi", "text": "body", "cc": "x"}),
        ("email.reply", {"text": "Thanks"}),
        ("email.reply", {"messageId": "FAKE-M1"}),
        ("email.reply", {"messageId": "FAKE-M1", "text": "Thanks", "replyAll": "yes"}),
        ("email.get", {}),
        ("email.list", {"limit": 0}),
        ("email.list", {"unread": "yes"}),
        ("email.list", {"after": "yesterday"}),
        ("email.list", {"pageToken": "abc"}),
        ("email.listNew", {"cursor": "FAKE-CUR-1", "pageToken": "abc"}),
    ],
)
def test_missing_or_bad_email_input_is_invalid(client, action, payload):
    assert_error(run(client, action, payload), 400, "INVALID_INPUT")


def test_outlook_gets_the_same_actions(client):
    sent = data(
        run(
            client,
            "email.send",
            {"to": ["asha@example.com"], "subject": "Hi", "text": "body"},
            connector="outlook",
        )
    )
    assert sent["message_id"].startswith("FAKE-")


def test_email_connectors_appear_in_the_fake_catalog(client):
    listed = {
        entry["id"]: entry
        for entry in data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    }
    assert listed["gmail"]["type"] == "email"
    assert listed["gmail"]["auth"] == "fake"
    assert [a["name"] for a in listed["gmail"]["actions"]] == [
        "email.send",
        "email.reply",
        "email.get",
        "email.list",
        "email.listNew",
    ]
    assert listed["outlook"]["actions"] == listed["gmail"]["actions"]
