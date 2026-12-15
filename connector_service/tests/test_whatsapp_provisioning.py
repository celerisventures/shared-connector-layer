"""mautrix provisioning calls, with a stand-in HTTP bridge."""

import asyncio
import hashlib
import json

import httpx
import pytest

from connector_service.adapters.whatsapp.mautrix_provisioning import MautrixProvisioning
from connector_service.config.settings import load_settings
from connector_service.core.errors import ConnectorError

SECRET = "provision-secret-for-tests"
BOT = "@connectorbot:connector.local"
PHONE = "919800000000"


def settings():
    digest = hashlib.sha256(b"acme-secret").hexdigest()
    return load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"acme:{digest}",
            "USE_FAKE_ADAPTERS": "false",
            "MATRIX_SERVER_NAME": "connector.local",
            "MATRIX_HOMESERVER_URL": "http://synapse:8008",
            "MATRIX_BOT_ACCESS_TOKEN": "bot-token-for-tests",
            "MAUTRIX_PROVISIONING_URL": "http://mautrix-whatsapp:29318",
            "MAUTRIX_PROVISIONING_SECRET": SECRET,
        }
    )


def adapter(handler) -> MautrixProvisioning:
    return MautrixProvisioning(settings(), transport=httpx.MockTransport(handler))


def test_start_pairing_reads_the_code_from_display_and_wait():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["Authorization"] == f"Bearer {SECRET}"
        assert request.url.params["user_id"] == BOT
        if request.url.path.endswith("/login/start/phone"):
            assert json.loads(request.content)["user_id"] == BOT
            return httpx.Response(
                200,
                json={
                    "login_id": "login-a",
                    "type": "user_input",
                    "step_id": "fi.mau.whatsapp.login.phone",
                },
            )
        assert request.url.path.endswith(
            "/login/step/login-a/fi.mau.whatsapp.login.phone/user_input"
        )
        assert b"919800000000" in request.content
        return httpx.Response(
            200,
            json={
                "login_id": "login-a",
                "type": "display_and_wait",
                "step_id": "fi.mau.whatsapp.login.code",
                "txn_id": "txn-1",
                "display_and_wait": {"type": "code", "data": "ABCD-EFGH"},
            },
        )

    started = asyncio.run(adapter(handler).start_pairing(PHONE))
    assert (started.login_id, started.code, started.step_id, started.txn_id) == (
        "login-a",
        "ABCD-EFGH",
        "fi.mau.whatsapp.login.code",
        "txn-1",
    )
    assert len(seen) == 2


def test_wait_for_pairing_reads_the_completed_login_id():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith(
            "/login/step/login-a/fi.mau.whatsapp.login.code/display_and_wait"
        )
        assert request.url.params["txn_id"] == "txn-1"
        return httpx.Response(
            200,
            json={"type": "complete", "complete": {"user_login_id": "919800000000"}},
        )

    finished = asyncio.run(
        adapter(handler).wait_for_pairing("login-a", "fi.mau.whatsapp.login.code", "txn-1")
    )
    assert (finished.status, finished.user_login_id) == ("connected", "919800000000")


def test_wait_for_a_missing_pairing_is_expired():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Login process not found")

    finished = asyncio.run(
        adapter(handler).wait_for_pairing("login-a", "fi.mau.whatsapp.login.code", "")
    )
    assert finished.status == "expired"


def test_login_status_maps_connected_pending_and_absent():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/logins")
        return httpx.Response(
            200,
            json={
                "logins": [
                    {"id": "login-a", "state": "CONNECTED"},
                    {"id": "login-b", "state": "CONNECTING"},
                    {"id": "login-c", "state": "LOGGED_OUT"},
                ]
            },
        )

    bridge = adapter(handler)
    assert asyncio.run(bridge.login_status("login-a")) == "connected"
    assert asyncio.run(bridge.login_status("login-b")) == "pending"
    assert asyncio.run(bridge.login_status("login-c")) == "logged_out"
    assert asyncio.run(bridge.login_status("missing")) == "logged_out"


def test_logout_posts_that_login_only():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={})

    asyncio.run(adapter(handler).logout("login-a"))
    assert seen == ["/_matrix/provision/v3/logout/login-a"]


def test_logout_of_an_unknown_login_is_success():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Login not found: do-not-leak")

    asyncio.run(adapter(handler).logout("missing"))


def test_a_non_json_error_body_is_not_returned():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="vendor-body-do-not-leak")

    with pytest.raises(ConnectorError) as caught:
        asyncio.run(adapter(handler).start_pairing(PHONE))
    assert caught.value.code == "PROVIDER_ERROR"
    assert "vendor-body-do-not-leak" not in caught.value.message
    assert "29318" not in caught.value.message
    assert SECRET not in caught.value.message
