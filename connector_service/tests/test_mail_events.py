"""B9 mail.poll: mail.received + CURSOR_EXPIRED overlap recovery."""

import asyncio
import base64
from datetime import datetime, timezone

import httpx
import pytest

from connector_service.adapters.email.fake_email import FakeEmail
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import DONE, MemoryTaskQueue
from connector_service.application.events import DELIVER_JOB, delivery_handler
from connector_service.application.mail_events import MAIL_CURSOR, poll_connection
from connector_service.application.scheduler import run_once
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential

run = asyncio.run
OWNER = "voicelink"
SETTINGS = load_settings({
    "APP_ENV": "test", "PRODUCTS": f"voicelink:{'ab' * 32}",
    "WEBHOOK_URL_VOICELINK": "https://product.test/events", "WEBHOOK_SECRET_VOICELINK": "e" * 40,
})


@pytest.fixture
def world():
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    queue = MemoryTaskQueue()
    adapters = AdapterRegistry()
    adapters.register("gmail", fake=FakeEmail)
    oauth = AdapterRegistry()
    connection = run(store.create_connection(Scope(OWNER), "gmail", "fake@example.com"))
    run(secrets.save(connection.id, OAuthCredential("fake-token")))
    return store, secrets, queue, adapters, oauth, connection


def drain_deliveries(queue, secret="event-secret"):
    posted = []

    def handle(request):
        posted.append(request)
        return httpx.Response(200)

    handler = delivery_handler(SETTINGS, transport=httpx.MockTransport(handle))
    while run(run_once(queue, {DELIVER_JOB: handler})):
        pass
    return posted


def test_bootstrap_cursor_imports_no_old_mail(world):
    store, secrets, queue, adapters, oauth, connection = world
    run(
        poll_connection(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            queue=queue,
            settings=SETTINGS,
            product_id=OWNER,
            connection_id=connection.id,
            use_fake=True,
            overlap_seconds=86400,
        )
    )
    assert run(store.get_cursor(connection.id, MAIL_CURSOR)) == "FAKE-CUR-1"
    assert drain_deliveries(queue) == []


def test_poll_emits_mail_received_then_saves_cursor(world):
    store, secrets, queue, adapters, oauth, connection = world
    run(store.set_cursor(connection.id, MAIL_CURSOR, "FAKE-CUR-1"))
    run(
        poll_connection(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            queue=queue,
            settings=SETTINGS,
            product_id=OWNER,
            connection_id=connection.id,
            use_fake=True,
            overlap_seconds=86400,
        )
    )
    posted = drain_deliveries(queue)
    assert len(posted) == 1
    body = posted[0].content.decode()
    assert '"type":"mail.received"' in body
    assert "FAKE-M-NEW" in body
    assert run(store.get_cursor(connection.id, MAIL_CURSOR)) == "FAKE-CUR-1"
    assert all(job["status"] == DONE for job in queue._jobs.values() if job["type"] == DELIVER_JOB)


def test_expired_cursor_overlap_then_resets(world):
    store, secrets, queue, adapters, oauth, connection = world
    run(store.set_cursor(connection.id, MAIL_CURSOR, "expired-history"))
    run(
        poll_connection(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            queue=queue,
            settings=SETTINGS,
            product_id=OWNER,
            connection_id=connection.id,
            use_fake=True,
            overlap_seconds=86400 * 3650,  # wide enough to cover seeded fake mail
            now=datetime(2026, 12, 7, tzinfo=timezone.utc),
        )
    )
    posted = drain_deliveries(queue)
    subjects = [req.content.decode() for req in posted]
    assert any("FAKE-M1" in body or "Welcome" in body for body in subjects)
    assert run(store.get_cursor(connection.id, MAIL_CURSOR)) == "FAKE-CUR-1"


def test_duplicate_poll_does_not_double_queue_same_message(world):
    store, secrets, queue, adapters, oauth, connection = world
    run(store.set_cursor(connection.id, MAIL_CURSOR, "FAKE-CUR-1"))
    kwargs = dict(
        store=store,
        secrets=secrets,
        adapters=adapters,
        oauth_adapters=oauth,
        queue=queue,
        settings=SETTINGS,
        product_id=OWNER,
        connection_id=connection.id,
        use_fake=True,
        overlap_seconds=86400,
    )
    run(poll_connection(**kwargs))
    run(poll_connection(**kwargs))
    deliver_jobs = [job for job in queue._jobs.values() if job["type"] == DELIVER_JOB]
    assert len(deliver_jobs) == 1
