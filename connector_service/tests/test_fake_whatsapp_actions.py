"""WhatsApp actions in fake mode: catalog, send, and media."""

import pytest

from connector_service.tests.test_fake_actions import (
    HEADERS,
    assert_error,
    connect,
    data,
    make_client,
)


@pytest.fixture
def client():
    return make_client()


def test_whatsapp_is_in_the_catalog(client):
    listed = data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    by_id = {entry["id"]: entry for entry in listed}
    assert "whatsapp" in by_id
    whatsapp = by_id["whatsapp"]
    assert (whatsapp["type"], whatsapp["auth"]) == ("messaging", "fake")
    assert [action["name"] for action in whatsapp["actions"]] == ["message.send", "media.get"]
    send = whatsapp["actions"][0]
    media = whatsapp["actions"][1]
    assert (send["required"], send["writes"]) == (["to", "text"], True)
    assert (media["required"], media["writes"]) == (["mediaId"], False)


def test_fake_connection_stores_the_login(client):
    made = connect(client, "whatsapp")
    assert (made["connector"], made["status"], made["account_label"]) == (
        "whatsapp",
        "connected",
        "919800000000",
    )


def test_message_send_answers(client):
    connection_id = connect(client, "whatsapp")["id"]
    sent = data(
        client.post(
            f"/v1/connections/{connection_id}/actions/message.send",
            headers={**HEADERS, "Idempotency-Key": "wa-send-1"},
            json={"to": "919800000000", "text": "hello"},
        )
    )
    assert sent["to"] == "919800000000"
    assert sent["messageId"]
    assert sent["sentAt"]
    assert "hello" not in sent.values()


def test_media_get_answers_for_the_fake_id(client):
    connection_id = connect(client, "whatsapp")["id"]
    got = data(
        client.post(
            f"/v1/connections/{connection_id}/actions/media.get",
            headers=HEADERS,
            json={"mediaId": "fake-media"},
        )
    )
    assert got["mimeType"] == "image/png"
    assert got["filename"]
    assert got["contentBase64"]


@pytest.mark.parametrize("to", ["++91", "123", ""])
def test_a_bad_recipient_is_invalid(client, to):
    connection_id = connect(client, "whatsapp")["id"]
    response = client.post(
        f"/v1/connections/{connection_id}/actions/message.send",
        headers={**HEADERS, "Idempotency-Key": f"wa-bad-{to}"},
        json={"to": to, "text": "hello"},
    )
    assert_error(response, 400, "INVALID_INPUT")


def test_unknown_media_is_not_found(client):
    connection_id = connect(client, "whatsapp")["id"]
    response = client.post(
        f"/v1/connections/{connection_id}/actions/media.get",
        headers=HEADERS,
        json={"mediaId": "missing"},
    )
    assert_error(response, 404, "NOT_FOUND")
