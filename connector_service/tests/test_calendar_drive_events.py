"""BX1: calendar.updated and drive.fileChanged via the B9 delivery pipeline."""

import asyncio
import base64
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from connector_service.adapters.calendar.fake_calendar import FakeCalendar
from connector_service.adapters.files.fake_files import FakeFiles
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.application.calendar_events import CALENDAR_CURSOR, poll_connection as poll_cal
from connector_service.application.drive_events import DRIVE_CURSOR, poll_connection as poll_drive
from connector_service.application.events import DELIVER_JOB, delivery_handler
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


def drain(queue):
    posted = []

    def handle(request):
        posted.append(request.content.decode())
        return httpx.Response(200)

    handler = delivery_handler(SETTINGS, transport=httpx.MockTransport(handle))
    while run(run_once(queue, {DELIVER_JOB: handler})):
        pass
    return posted


@pytest.fixture
def base():
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    queue = MemoryTaskQueue()
    oauth = AdapterRegistry()
    return store, secrets, queue, oauth


def test_calendar_bootstrap_then_emits_updated(base):
    store, secrets, queue, oauth = base
    adapters = AdapterRegistry()
    adapters.register("gcalendar", fake=FakeCalendar)
    connection = run(store.create_connection(Scope(OWNER), "gcalendar", "cal@example.com"))
    run(secrets.save(connection.id, OAuthCredential("token")))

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
        lookback_seconds=86400 * 30,
    )
    run(poll_cal(**kwargs))
    assert run(store.get_cursor(connection.id, CALENDAR_CURSOR))
    assert drain(queue) == []

    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    run(store.set_cursor(connection.id, CALENDAR_CURSOR, past))
    run(poll_cal(**kwargs))
    bodies = drain(queue)
    assert len(bodies) == 1
    assert '"type":"calendar.updated"' in bodies[0]
    assert "FAKE-E1" in bodies[0]


def test_drive_bootstrap_then_emits_file_changed(base):
    store, secrets, queue, oauth = base
    adapters = AdapterRegistry()
    adapters.register("gdrive", fake=FakeFiles)
    connection = run(store.create_connection(Scope(OWNER), "gdrive", "drive@example.com"))
    run(secrets.save(connection.id, OAuthCredential("token")))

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
    )
    run(poll_drive(**kwargs))
    assert run(store.get_cursor(connection.id, DRIVE_CURSOR))
    assert drain(queue) == []

    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    run(store.set_cursor(connection.id, DRIVE_CURSOR, past))
    run(poll_drive(**kwargs))
    bodies = drain(queue)
    assert len(bodies) == 1
    assert '"type":"drive.fileChanged"' in bodies[0]
    assert "FAKE-F1" in bodies[0]
    assert "content" not in bodies[0] or "contentBase64" not in bodies[0]


def test_drive_event_has_metadata_only_not_bytes(base):
    store, secrets, queue, oauth = base
    adapters = AdapterRegistry()
    adapters.register("gdrive", fake=FakeFiles)
    connection = run(store.create_connection(Scope(OWNER), "gdrive", "drive@example.com"))
    run(secrets.save(connection.id, OAuthCredential("token")))
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    run(store.set_cursor(connection.id, DRIVE_CURSOR, past))
    run(
        poll_drive(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            queue=queue,
            settings=SETTINGS,
            product_id=OWNER,
            connection_id=connection.id,
            use_fake=True,
        )
    )
    body = drain(queue)[0]
    assert "notes.txt" in body
    assert "hello" not in body
