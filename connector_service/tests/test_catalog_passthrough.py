"""GET /v1/connectors, and the raw passthrough."""

from urllib.parse import parse_qs

import httpx
import pytest

from connector_service.config.registry import raw_adapters
from connector_service.tests.a8_world import World
from connector_service.tests.test_oauth_flow import HEADERS, MEMRY_SECRET, assert_error


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def catalog(world):
    listed = data(world.client.get("/v1/connectors", headers=HEADERS))["connectors"]
    return {entry["id"]: entry for entry in listed}


# catalog


def test_the_catalog_lists_what_works_with_real_adapters():
    listed = catalog(World())
    assert list(listed) == ["slack"]
    slack = listed["slack"]
    assert (slack["type"], slack["auth"], slack["passthrough"]) == ("chat", "oauth", True)
    send = next(a for a in slack["actions"] if a["name"] == "message.send")
    assert (send["required"], send["writes"]) == (["target", "text"], True)
    # The inputs the caller fills in, and the result, so a form or a tool
    # definition can be built without a second list to keep in step.
    assert send["input"] == [
        {
            "name": "target",
            "type": "text",
            "required": True,
            "note": "Channel id or name, or a user id",
        },
        {"name": "text", "type": "longtext", "required": True},
    ]
    assert send["output"] == {"type": "object", "ref": "SentMessage"}
    assert [a["name"] for a in slack["actions"]] == [
        "message.send",
        "channel.list",
        "user.findByEmail",
    ]


def test_the_catalog_in_fake_mode():
    listed = catalog(World(use_fake="true"))
    assert list(listed) == ["slack", "hubspot"]
    assert (listed["slack"]["auth"], listed["slack"]["passthrough"]) == ("fake", False)
    assert listed["hubspot"]["type"] == "crm"


def test_the_catalog_needs_the_product_secret():
    assert World().client.get("/v1/connectors").status_code == 401


# passthrough


def test_an_allowed_read_goes_to_slack_with_our_token():
    world = World()
    connection = world.connect()
    got = data(
        world.raw(
            connection,
            "conversations.history",
            query_string={"channel": "C1", "limit": "2"},
        )
    )
    assert got == {"status": 200, "body": {"ok": True, "channels": []}}
    [sent] = world.sent_to_slack
    assert (sent.url.scheme, sent.url.host, sent.url.path) == (
        "https",
        "slack.com",
        "/api/conversations.history",
    )
    assert parse_qs(sent.content.decode()) == {"channel": ["C1"], "limit": ["2"]}
    assert sent.headers["Authorization"] == "Bearer xoxb-secret-token"
    assert world.audit() == [(connection, "raw", "ok")]


def test_the_callers_headers_are_not_forwarded():
    world = World()
    headers = {**HEADERS, "Cookie": "session=1", "X-Forwarded-Host": "evil.example"}
    data(world.raw(world.connect(), "users.list", headers=headers))
    [sent] = world.sent_to_slack
    assert "product-secret" not in str(sent.headers)
    assert "cookie" not in sent.headers and "x-forwarded-host" not in sent.headers


@pytest.mark.parametrize(
    "path",
    [
        "https://evil.example/api/users.list",
        "https%3A%2F%2Fevil.example%2Fusers.list",
        "//evil.example/users.list",
        "%2F%2Fevil.example%2Fusers.list",
        "/users.list",
        "../users.list",
        "users.list/../chat.postMessage",
        "%2e%2e/users.list",
        "%252e%252e%252fusers.list",
        "users.list%3Ftoken%3Dx",
        "users.list%23",
        "users.list/",
        "@evil.example",
        "chat.postMessage",
        "auth.revoke",
        "oauth.v2.access",
    ],
)
def test_nothing_outside_the_list_leaves_the_service(path):
    world = World()
    response = world.raw(world.connect(), path)
    assert response.status_code != 200
    assert world.sent_to_slack == []


def test_a_token_cannot_be_supplied_by_the_caller():
    world = World()
    response = world.raw(world.connect(), "users.list", query_string={"token": "xoxb-theirs"})
    assert_error(response, 400, "INVALID_INPUT")
    assert world.sent_to_slack == []


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_only_get_is_allowed(method):
    world = World()
    connection = world.connect()
    response = getattr(world.client, method)(
        f"/v1/connections/{connection}/raw/users.list", headers=HEADERS
    )
    assert response.status_code == 405
    assert world.sent_to_slack == []


def test_redirects_are_never_followed():
    world = World()
    world.slack_reply = lambda request: httpx.Response(
        302, headers={"Location": "https://evil.example/"}
    )
    assert_error(world.raw(world.connect(), "users.list"), 502, "PROVIDER_ERROR")
    assert len(world.sent_to_slack) == 1


@pytest.mark.parametrize(
    "reply, status, code",
    [
        (httpx.Response(200, json={"ok": False, "error": "vendor-words"}), 502, "PROVIDER_ERROR"),
        (httpx.Response(500, text="vendor-words"), 502, "PROVIDER_ERROR"),
        (httpx.Response(429, text="vendor-words"), 429, "RATE_LIMITED"),
        (httpx.Response(200, json={"ok": False, "error": "channel_not_found"}), 404, "NOT_FOUND"),
    ],
)
def test_vendor_failures_become_our_errors_without_the_vendor_body(reply, status, code):
    world = World()
    world.slack_reply = lambda request: reply
    connection = world.connect()
    response = world.raw(connection, "users.list")
    assert_error(response, status, code)
    assert "vendor-words" not in response.get_data(as_text=True)
    assert world.audit() == [(connection, "raw", code)]


def test_a_dead_token_marks_the_connection():
    world = World()
    world.slack_reply = lambda r: httpx.Response(200, json={"ok": False, "error": "token_revoked"})
    connection = world.connect()
    assert_error(world.raw(connection, "users.list"), 409, "NEEDS_RECONNECT")
    assert world.status(connection) == "needs_attention"


def test_passthrough_is_scoped_and_needs_a_live_connection():
    world = World()
    connection = world.connect()
    other = {"Authorization": f"Bearer {MEMRY_SECRET}"}
    assert_error(world.raw(connection, "users.list", headers=other), 404, "NOT_FOUND")
    world.disconnect(connection)
    assert_error(world.raw(connection, "users.list"), 409, "NEEDS_RECONNECT")
    assert world.sent_to_slack == []


def test_no_passthrough_in_fake_mode_or_for_a_connector_without_it():
    fake = World(use_fake="true")
    assert_error(fake.raw(fake.connect(), "users.list"), 404, "NOT_FOUND")
    real = World()
    assert_error(real.raw(real.connect("hubspot"), "users.list"), 404, "NOT_FOUND")
    assert fake.sent_to_slack == real.sent_to_slack == []


def test_the_running_service_has_slack_passthrough():
    assert raw_adapters.get("slack", use_fake=False).paths >= {"users.list"}
