"""The audit log, and disconnecting."""

from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.tests.a8_world import World
from connector_service.tests.test_oauth_flow import HEADERS, MEMRY_SECRET, assert_error, run

SEND = {"target": "FAKE-C1", "text": "private words"}


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


# audit


def test_an_action_is_audited_without_secrets_or_message_text():
    world = World()
    connection = world.connect()
    data(world.act(connection, "message.send", SEND))
    assert world.audit() == [(connection, "message.send", "ok")]
    shown = repr(world.store._audit)
    assert "private words" not in shown and "xoxb-secret-token" not in shown


def test_a_failed_action_is_audited_with_its_error_code():
    world = World()
    connection = world.connect()
    assert_error(
        world.act(connection, "message.send", {"target": "nowhere", "text": "x"}), 404, "NOT_FOUND"
    )
    assert world.audit() == [(connection, "message.send", "NOT_FOUND")]


def test_an_unexpected_failure_is_audited_as_internal_error():
    world = World()
    connection = world.connect()

    async def broken(*args):
        raise ValueError("xoxb-secret-token")

    world.chat.send_message = broken
    assert_error(world.act(connection, "message.send", SEND), 500, "INTERNAL_ERROR")
    assert world.audit() == [(connection, "message.send", "INTERNAL_ERROR")]


def test_an_unknown_action_name_is_not_written_to_the_audit_log():
    world = World()
    assert_error(world.act(world.connect(), "xoxb-pasted-here"), 404, "NOT_FOUND")
    assert world.audit() == []


def test_a_failed_audit_write_does_not_make_a_sent_message_look_unsent(caplog):
    world = World()
    connection = world.connect()

    async def broken(*args):
        raise RuntimeError("mongodb://user:hunter2@host")

    world.store.add_audit = broken
    assert data(world.act(connection, "message.send", SEND))["channel_id"] == "FAKE-C1"
    assert "hunter2" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_connecting_through_oauth_is_audited():
    world = World()
    session = world.client.post(
        "/v1/connections/session",
        headers=HEADERS,
        json={"connector": "slack", "returnUrl": "https://product.example/done?tab=apps"},
    )
    state = data(session)["connectUrl"].split("state=")[1]
    world.client.get("/v1/oauth/slack/callback", query_string={"state": state, "code": "c0de"})
    [(_, action, outcome)] = world.audit()
    assert (action, outcome) == ("connect", "ok")
    assert "c0de" not in repr(world.store._audit)


def test_making_a_fake_connection_is_audited():
    world = World(use_fake="true")
    made = data(
        world.client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "slack"})
    )
    assert world.audit() == [(made["id"], "connect", "ok")]


# disconnect


def test_disconnect_revokes_and_deletes_the_credential():
    world = World()
    connection = world.connect()
    assert data(world.disconnect(connection)) == {
        "id": connection,
        "status": "disconnected",
        "revoked": True,
    }
    assert world.oauth.revoked == ["xoxb-secret-token"]
    assert world.secret(connection) is None
    assert world.status(connection) == "disconnected"
    assert world.audit() == [(connection, "disconnect", "ok")]
    assert_error(world.act(connection, "channel.list"), 409, "NEEDS_RECONNECT")


def test_another_product_cannot_disconnect():
    world = World()
    connection = world.connect()
    other = {"Authorization": f"Bearer {MEMRY_SECRET}"}
    assert_error(world.disconnect(connection, other), 404, "NOT_FOUND")
    assert world.oauth.revoked == []
    assert world.secret(connection) is not None


def test_disconnecting_twice_does_nothing_the_second_time():
    world = World()
    connection = world.connect()
    data(world.disconnect(connection))
    assert data(world.disconnect(connection))["revoked"] is None
    assert len(world.oauth.revoked) == 1


def test_a_failed_revoke_still_deletes_the_credential_and_says_so():
    world = World()
    connection = world.connect()
    world.oauth.revoke_error = ConnectorError("PROVIDER_ERROR", "no", retryable=True)
    assert data(world.disconnect(connection))["revoked"] is False
    assert world.secret(connection) is None
    assert world.status(connection) == "disconnected"
    assert world.audit() == [(connection, "disconnect", "PROVIDER_ERROR")]


def test_an_unexpected_revoke_failure_still_deletes_the_credential():
    world = World()
    connection = world.connect()
    world.oauth.revoke_error = ValueError("xoxb-secret-token")
    assert data(world.disconnect(connection))["revoked"] is False
    assert world.secret(connection) is None


def test_an_unreadable_credential_can_still_be_disconnected():
    world = World()
    connection = world.connect()
    run(world.store.put_secret(connection, "v1:garbage"))
    assert data(world.disconnect(connection))["revoked"] is False
    assert world.secret(connection) is None


def test_a_shared_token_is_revoked_only_with_the_last_connection():
    world = World()
    first, second = world.connect(), world.connect()
    assert data(world.disconnect(first))["revoked"] is None
    assert world.oauth.revoked == []
    assert world.secret(first) is None and world.secret(second) is not None
    assert data(world.disconnect(second))["revoked"] is True
    assert world.oauth.revoked == ["xoxb-secret-token"]


def test_a_different_token_does_not_stop_revoking():
    world = World()
    first = world.connect()
    world.connect(token="xoxb-other")
    assert data(world.disconnect(first))["revoked"] is True


def test_another_products_connection_is_not_looked_at():
    world = World()
    world.connect(scope=Scope("memry"))
    assert data(world.disconnect(world.connect()))["revoked"] is True


def test_a_fake_connection_has_nothing_to_revoke():
    world = World(use_fake="true")
    connection = world.connect(token=None)
    assert data(world.disconnect(connection))["revoked"] is None
    assert world.secret(connection) is None
    assert world.oauth.revoked == []


def test_a_connector_without_oauth_has_nothing_to_revoke():
    world = World()
    connection = world.connect("hubspot")
    assert data(world.disconnect(connection))["revoked"] is None
    assert world.secret(connection) is None


def test_a_real_credential_is_revoked_even_in_fake_mode():
    world = World(use_fake="true")
    assert data(world.disconnect(world.connect()))["revoked"] is True
    assert world.oauth.revoked == ["xoxb-secret-token"]


def test_a_refusal_arriving_after_disconnect_leaves_it_disconnected():
    world = World()
    connection = world.connect()

    async def disconnected_meanwhile(*args):
        await world.store.set_connection_status(connection, "disconnected")
        raise ConnectorError("NEEDS_RECONNECT", "revoked")

    world.chat.send_message = disconnected_meanwhile
    assert_error(world.act(connection, "message.send", SEND), 409, "NEEDS_RECONNECT")
    assert world.status(connection) == "disconnected"
