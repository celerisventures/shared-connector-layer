import hashlib
import logging
from datetime import datetime, timezone

import pytest

from connector_service.app import create_app
from connector_service.application.actions import ActionRegistry
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.chat import SentMessage
from connector_service.core.connections import Connection, Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

SECRET = "product-secret-for-tests"
SECRET_HASH = hashlib.sha256(SECRET.encode()).hexdigest()
MEMRY = "memry-secret-for-tests"
MEMRY_HASH = hashlib.sha256(MEMRY.encode()).hexdigest()
NOW = datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc)
OWNER = Scope("voicelink")
HEADERS = {
    "Authorization": f"Bearer {SECRET}",
}
SEND = "/v1/connections/c1/actions/message.send"


class StubStore:
    """Only what the action route reads. The store's own rules are in test_metadata_store.py."""

    def __init__(self, status="connected"):
        self.connection = Connection("c1", OWNER, "slack", status, "Test workspace", NOW)
        self._idempotency = {}

    async def get_connection(self, scope, connection_id):
        if connection_id == self.connection.id and scope == self.connection.scope:
            return self.connection
        return None

    async def reserve_idempotency(self, connection_id, action, key, fingerprint):
        from connector_service.core.connections import IdempotencyRecord

        name = (connection_id, action, key)
        record = self._idempotency.get(name)
        if record is None:
            self._idempotency[name] = {
                "fingerprint": fingerprint,
                "state": "running",
                "result": None,
            }
            return IdempotencyRecord("new")
        if record["fingerprint"] != fingerprint:
            return IdempotencyRecord("conflict")
        return IdempotencyRecord(record["state"], record["result"])

    async def finish_idempotency(self, connection_id, action, key, status, result):
        record = self._idempotency.get((connection_id, action, key))
        if record:
            record.update(state=status, result=result)

    async def add_audit(self, scope, connection_id, action, outcome):
        return None


class StubSecrets:
    async def get(self, connection_id):
        return OAuthCredential(access_token="xoxb-stored-token")


def make_client(handler=None, status="connected", use_fake="false", **parts):
    async def send(adapter, credential, payload):
        return SentMessage(f"{adapter}-1", payload["target"], NOW)

    actions = ActionRegistry()
    actions.register_action("slack", "message.send", handler or send, required=["target", "text"], writes=True)
    adapters = AdapterRegistry()
    adapters.register("slack", real=lambda: "real", fake=lambda: "fake")
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{SECRET_HASH},memry:{MEMRY_HASH}",
            "USE_FAKE_ADAPTERS": use_fake,
        }
    )
    parts.setdefault("store", StubStore(status))
    parts.setdefault("secrets", StubSecrets())
    app = create_app(settings, actions=actions, adapters=adapters, **parts)
    return app.test_client()


def post(client, url=SEND, headers=None, **body):
    body.setdefault("json", {"target": "C123", "text": "hello"})
    if headers is None:
        headers = {**HEADERS, "Idempotency-Key": "test-key"}
    elif "Idempotency-Key" not in headers and "Authorization" in headers:
        headers = {**headers, "Idempotency-Key": "test-key"}
    return client.post(url, headers=headers, **body)


def assert_error(response, status, code):
    assert response.status_code == status
    body = response.get_json()
    assert body["ok"] is False
    assert body["error"]["code"] == code
    assert set(body["error"]) == {"code", "message", "retryable"}


def test_health_needs_no_auth():
    response = make_client().get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "data": {"status": "up"}}


def test_action_runs_and_replies_in_the_agreed_shape():
    response = post(make_client())
    assert response.status_code == 200
    assert response.get_json() == {
        "ok": True,
        "data": {"message_id": "real-1", "channel_id": "C123", "sent_at": "2026-12-04T10:30:00+00:00"},
    }


def test_fake_setting_picks_the_fake_adapter():
    response = post(make_client(use_fake="true"))
    assert response.get_json()["data"]["message_id"] == "fake-1"


def test_handler_gets_the_stored_credential():
    seen = []

    async def handler(adapter, credential, payload):
        seen.append(credential.access_token)
        return {}

    post(make_client(handler))
    assert seen == ["xoxb-stored-token"]


@pytest.mark.parametrize(
    "authorization",
    [None, "", "Bearer wrong", "Bearer ", f"Basic {SECRET}", SECRET, f"Bearer {SECRET_HASH}", "Bearer café"],
)
def test_wrong_or_missing_secret_is_unauthorized(authorization):
    headers = {k: v for k, v in HEADERS.items() if k != "Authorization"}
    if authorization is not None:
        headers["Authorization"] = authorization
    assert_error(post(make_client(), headers=headers), 401, "UNAUTHORIZED")


def test_another_product_gets_not_found():
    headers = {"Authorization": f"Bearer {MEMRY}", "Idempotency-Key": "test-key"}
    assert_error(post(make_client(), headers=headers), 404, "NOT_FOUND")


def test_unknown_connection_is_not_found():
    assert_error(post(make_client(), "/v1/connections/nope/actions/message.send"), 404, "NOT_FOUND")


def test_unknown_action_is_not_found():
    assert_error(post(make_client(), "/v1/connections/c1/actions/message.shout"), 404, "NOT_FOUND")


def test_unknown_route_and_wrong_method_keep_the_reply_shape():
    client = make_client()
    assert_error(client.get("/v1/nothing", headers=HEADERS), 404, "NOT_FOUND")
    assert_error(client.get(SEND, headers=HEADERS), 405, "INVALID_INPUT")


@pytest.mark.parametrize("payload", [{}, {"target": "C1"}, {"target": "", "text": "x"}, {"target": "C1", "text": None}])
def test_missing_required_input_is_invalid_input(payload):
    assert_error(post(make_client(), json=payload), 400, "INVALID_INPUT")


@pytest.mark.parametrize("raw", ["not json", "[1, 2]", '"text"'])
def test_body_that_is_not_a_json_object_is_invalid_input(raw):
    response = make_client().post(SEND, headers=HEADERS, data=raw, content_type="application/json")
    assert_error(response, 400, "INVALID_INPUT")


@pytest.mark.parametrize("status", ["needs_attention", "disconnected"])
def test_connection_that_is_not_connected_needs_reconnect(status):
    assert_error(post(make_client(status=status)), 409, "NEEDS_RECONNECT")


def test_connector_error_is_mapped_to_its_status_and_retry_rule():
    async def handler(adapter, credential, payload):
        raise ConnectorError("RATE_LIMITED", "Try again shortly")

    response = post(make_client(handler))
    assert response.status_code == 429
    assert response.get_json() == {
        "ok": False,
        "error": {"code": "RATE_LIMITED", "message": "Try again shortly", "retryable": True},
    }


def test_unexpected_error_hides_its_details_from_reply_and_logs(caplog):
    async def handler(adapter, credential, payload):
        raise ValueError("vendor said xoxb-leaked-token")

    with caplog.at_level(logging.DEBUG):
        response = post(make_client(handler))

    assert_error(response, 500, "INTERNAL_ERROR")
    reply = response.get_data(as_text=True)
    for leaked in ("xoxb", "ValueError", "Traceback"):
        assert leaked not in reply
    assert "xoxb" not in caplog.text
    assert "ValueError" in caplog.text  # still enough to find the fault


def test_actions_without_a_store_fail_cleanly():
    assert_error(post(make_client(store=None)), 500, "INTERNAL_ERROR")


@pytest.mark.parametrize("products", ["", "voicelink:not-a-hash", f"voicelink:{SECRET}"])
def test_products_must_pair_an_id_with_a_secret_hash(products):
    with pytest.raises(RuntimeError, match="PRODUCTS"):
        load_settings({"APP_ENV": "test", "PRODUCTS": products})


def test_registering_an_action_twice_is_refused():
    async def handler(adapter, credential, payload):
        return {}

    actions = ActionRegistry()
    actions.register_action("slack", "channel.list", handler, required=[], writes=False)
    with pytest.raises(ValueError):
        actions.register_action("slack", "channel.list", handler, required=[], writes=False)
