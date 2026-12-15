"""Product acme cannot see or receive product other's WhatsApp connection."""

import asyncio
import base64
import hashlib
import json

import httpx

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.application.events import SIGNATURE_HEADER, publish_event, verify_signature
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.worker import work_once

ACME = "acme-secret-for-tests"
OTHER = "other-secret-for-tests"
ACME_WEBHOOK = "http://acme.test/events"
OTHER_WEBHOOK = "http://other.test/events"
ACME_SIGNING = "a" * 32
OTHER_SIGNING = "o" * 32


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def world():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"acme:{_digest(ACME)},other:{_digest(OTHER)}",
            "USE_FAKE_ADAPTERS": "true",
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "ALLOWED_RETURN_URLS": "https://product.example/done",
            "WEBHOOK_URL_ACME": ACME_WEBHOOK,
            "WEBHOOK_SECRET_ACME": ACME_SIGNING,
            "WEBHOOK_URL_OTHER": OTHER_WEBHOOK,
            "WEBHOOK_SECRET_OTHER": OTHER_SIGNING,
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    client = create_app(settings, store=store, secrets=secrets).test_client()
    return settings, store, secrets, client


def headers(secret: str) -> dict:
    return {"Authorization": f"Bearer {secret}"}


def test_acme_cannot_get_or_delete_others_connection_or_receive_its_event():
    settings, store, secrets, client = world()

    async def seed():
        connection = await store.create_connection(
            Scope("other"), "whatsapp", "919800000000", "opaque-other", "login-other"
        )
        await secrets.save(
            connection.id, OAuthCredential("fake-whatsapp-token", account_id="login-other")
        )
        return connection

    connection = asyncio.run(seed())
    listed = client.get("/v1/connections", headers=headers(ACME))
    assert listed.status_code == 200
    assert listed.get_json()["data"]["connections"] == []
    denied = client.delete(f"/v1/connections/{connection.id}", headers=headers(ACME))
    assert (denied.status_code, denied.get_json()["error"]["code"]) == (404, "NOT_FOUND")
    still = asyncio.run(store.get_connection(Scope("other"), connection.id))
    assert still.status == "connected"

    received = []

    def handle(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(204)

    queue = MemoryTaskQueue()
    asyncio.run(
        publish_event(
            queue=queue,
            settings=settings,
            connection=connection,
            event_type="message.received",
            key="evt-other",
            data={"eventId": "evt-other", "text": "for other"},
        )
    )
    transport = httpx.MockTransport(handle)
    assert asyncio.run(work_once(queue, settings, transport=transport)) is True
    assert asyncio.run(work_once(queue, settings, transport=transport)) is False
    assert [str(request.url) for request in received] == [OTHER_WEBHOOK]
    body = received[0].content
    assert verify_signature(OTHER_SIGNING, body, received[0].headers[SIGNATURE_HEADER])
    assert not verify_signature(ACME_SIGNING, body, received[0].headers[SIGNATURE_HEADER])
    event = json.loads(body)
    assert event["reference"] == "opaque-other"
    assert event["connectionId"] == connection.id
    assert ACME_WEBHOOK not in json.dumps([str(request.url) for request in received])
