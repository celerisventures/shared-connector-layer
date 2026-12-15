"""Platform-only admin routes for Bridge."""

from __future__ import annotations

import base64
import hashlib

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope

PLATFORM = "platform-secret-for-admin-tests"
VOICELINK = "voicelink-secret-for-admin-tests"
MEMRY = "memry-secret-for-admin-tests"


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def make_world(**extra_env):
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": (
                f"platform:{_digest(PLATFORM)},"
                f"voicelink:{_digest(VOICELINK)},"
                f"memry:{_digest(MEMRY)}"
            ),
            "USE_FAKE_ADAPTERS": "true",
            "PUBLIC_BASE_URL": "https://example.test",
            "ALLOWED_RETURN_URLS": "http://localhost:5174/connected",
            "SLACK_CLIENT_ID": "slack-id",
            "SLACK_CLIENT_SECRET": "slack-secret",
            "GOOGLE_CLIENT_ID": "",
            "GOOGLE_CLIENT_SECRET": "",
            **extra_env,
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    client = create_app(settings, store=store, secrets=secrets).test_client()
    return client, store, settings


def platform_headers():
    return {"Authorization": f"Bearer {PLATFORM}"}


def test_admin_refuses_non_platform_product():
    client, _, _ = make_world()
    res = client.get("/v1/admin/products", headers={"Authorization": f"Bearer {VOICELINK}"})
    assert res.status_code == 403
    assert res.get_json()["error"]["code"] == "FORBIDDEN"


def test_admin_products_lists_ids_only():
    client, _, _ = make_world()
    res = client.get("/v1/admin/products", headers=platform_headers())
    assert res.status_code == 200
    body = res.get_json()["data"]
    assert body == {
        "products": [{"id": "platform"}, {"id": "voicelink"}, {"id": "memry"}]
    }


def test_admin_usage_aggregates_connected_products():
    client, store, _ = make_world()
    import asyncio

    async def seed():
        await store.create_connection(Scope("platform"), "slack", "A", reference="u1")
        await store.create_connection(Scope("voicelink"), "slack", "B", reference="u2")
        await store.create_connection(Scope("memry"), "slack", "C", reference="tenant-hidden")
        disconnected = await store.create_connection(Scope("voicelink"), "gmail", "G")
        await store.set_connection_status(disconnected.id, "disconnected")
        await store.create_connection(Scope("memry"), "gmail", "G2")
        broken = await store.create_connection(Scope("memry"), "gmail", "G3")
        await store.set_connection_status(broken.id, "needs_attention", "refused by provider")
        attention_only = await store.create_connection(Scope("voicelink"), "outlook", "O1")
        await store.set_connection_status(
            attention_only.id, "needs_attention", "token revoked"
        )

    asyncio.run(seed())

    res = client.get("/v1/admin/usage", headers=platform_headers())
    assert res.status_code == 200
    by_id = {c["id"]: c for c in res.get_json()["data"]["connectors"]}
    assert by_id["slack"]["products"] == [
        {"id": "memry", "connectedCount": 1, "needsAttentionCount": 0},
        {"id": "platform", "connectedCount": 1, "needsAttentionCount": 0},
        {"id": "voicelink", "connectedCount": 1, "needsAttentionCount": 0},
    ]
    assert by_id["gmail"]["products"] == [
        {"id": "memry", "connectedCount": 1, "needsAttentionCount": 1}
    ]
    assert by_id["outlook"]["products"] == [
        {"id": "voicelink", "connectedCount": 0, "needsAttentionCount": 1}
    ]
    # No tenant/reference leakage
    dumped = str(res.get_json())
    assert "tenant-hidden" not in dumped
    assert "reference" not in dumped


def test_admin_integrations_booleans_only():
    client, _, _ = make_world()
    res = client.get("/v1/admin/integrations", headers=platform_headers())
    assert res.status_code == 200
    by_id = {i["id"]: i["configured"] for i in res.get_json()["data"]["integrations"]}
    assert by_id["slack"] is True
    assert by_id["google"] is False
    assert "secret" not in str(res.get_json()).lower() or "client_secret" not in str(
        res.get_json()
    ).lower()


def test_admin_variables_are_non_secret():
    client, _, _ = make_world()
    res = client.get("/v1/admin/variables", headers=platform_headers())
    assert res.status_code == 200
    data = res.get_json()["data"]
    assert data["APP_ENV"] == "test"
    assert data["PUBLIC_BASE_URL"] == "https://example.test"
    assert data["USE_FAKE_ADAPTERS"] is True
    assert data["ALLOWED_RETURN_URLS"] == ["http://localhost:5174/connected"]
    assert "WEBHOOK_URL_SET" in data
    assert "slack-secret" not in str(data)


def test_admin_reports_jira_setup():
    client, _, _ = make_world(JIRA_CLIENT_ID="jira-id", JIRA_CLIENT_SECRET="jira-secret")
    res = client.get("/v1/admin/integrations", headers=platform_headers())
    by_id = {i["id"]: i["configured"] for i in res.get_json()["data"]["integrations"]}
    assert by_id["jira"] is True
    assert "jira-secret" not in str(res.get_json())
    usage = client.get("/v1/admin/usage", headers=platform_headers()).get_json()
    assert "Jira" in {c["name"] for c in usage["data"]["connectors"]}
