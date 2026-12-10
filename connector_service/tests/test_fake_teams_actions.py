"""Teams three basic chat actions in fake mode (T1)."""

import pytest

from connector_service.tests.test_fake_actions import (
    HEADERS,
    connect,
    data,
    make_client,
    run,
)


@pytest.fixture
def client():
    return make_client()


def test_teams_is_in_the_catalog(client):
    listed = data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    by_id = {entry["id"]: entry for entry in listed}
    assert "teams" in by_id
    teams = by_id["teams"]
    assert (teams["type"], teams["auth"]) == ("chat", "fake")
    assert [a["name"] for a in teams["actions"]] == [
        "message.send",
        "channel.list",
        "user.findByEmail",
        "channel.watch",
        "channel.unwatch",
        "channel.watched",
    ]


def test_teams_message_send(client):
    sent = data(run(client, "teams", "message.send", {"target": "FAKE-C1", "text": "hello"}))
    assert sent["channel_id"] == "FAKE-C1"
    assert sent["message_id"].startswith("FAKE-")
    assert sent["sent_at"]


def test_teams_channel_list(client):
    page = data(run(client, "teams", "channel.list", {"limit": 10}))
    assert len(page["channels"]) == 3
    assert page["next_page_token"] is None


def test_teams_user_find_by_email(client):
    user = data(run(client, "teams", "user.findByEmail", {"email": "ASHA@example.com"}))
    assert user == {"id": "FAKE-U1", "name": "Asha Example", "email": "asha@example.com"}


def test_teams_fake_connection(client):
    made = connect(client, "teams")
    assert (made["connector"], made["status"]) == ("teams", "connected")
