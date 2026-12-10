"""Teams webhook handshake and clientState checks (T6)."""

import asyncio
import hashlib
from datetime import datetime, timedelta, timezone

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.app import create_app
from connector_service.application.chat_watches import client_state
from connector_service.config.settings import load_settings
from connector_service.core.chat import ChannelWatch, Watcher

SECRET = "t" * 40
TARGET = "11111111-1111-1111-1111-111111111111/19:general@thread.tacv2"


def make_app(store, queue):
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(b's').hexdigest()}",
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "TEAMS_WEBHOOK_SECRET": SECRET,
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    return create_app(settings, store=store, queue=queue).test_client()


def test_handshake_echoes_validation_token():
    client = make_app(MemoryMetadataStore(), MemoryTaskQueue())
    response = client.post("/v1/webhooks/teams?validationToken=challenge-1")
    assert response.status_code == 200
    assert response.data == b"challenge-1"
    assert response.headers["Content-Type"].startswith("text/plain")


def test_wrong_client_state_queues_nothing():
    store = MemoryMetadataStore()
    queue = MemoryTaskQueue()
    run = asyncio.run
    run(
        store.save_watch(
            ChannelWatch(
                "tenant-1",
                TARGET,
                "sub-1",
                datetime.now(timezone.utc) + timedelta(hours=1),
                "c1",
                (Watcher("voicelink", "c1", "u1"),),
            )
        )
    )
    client = make_app(store, queue)
    response = client.post(
        "/v1/webhooks/teams",
        json={
            "value": [
                {
                    "subscriptionId": "sub-1",
                    "clientState": "wrong",
                    "tenantId": "tenant-1",
                    "resource": f"teams('11111111-1111-1111-1111-111111111111')/channels('19:general@thread.tacv2')/messages('m1')",
                }
            ]
        },
    )
    assert response.status_code == 202
    assert run(queue.claim(["teams.message.fetch"], 30)) is None


def test_good_notification_queues_fetch():
    store = MemoryMetadataStore()
    queue = MemoryTaskQueue()
    run = asyncio.run
    run(
        store.save_watch(
            ChannelWatch(
                "tenant-1",
                TARGET,
                "sub-1",
                datetime.now(timezone.utc) + timedelta(hours=1),
                "c1",
                (Watcher("voicelink", "c1", "u1"),),
            )
        )
    )
    client = make_app(store, queue)
    state = client_state(SECRET, "tenant-1", TARGET)
    response = client.post(
        "/v1/webhooks/teams",
        json={
            "value": [
                {
                    "subscriptionId": "sub-1",
                    "clientState": state,
                    "tenantId": "tenant-1",
                    "resource": (
                        "teams('11111111-1111-1111-1111-111111111111')/"
                        "channels('19:general@thread.tacv2')/messages('m1')"
                    ),
                }
            ]
        },
    )
    assert response.status_code == 202
    job = run(queue.claim(["teams.message.fetch"], 30))
    assert job is not None
    assert job.type == "teams.message.fetch"
    assert job.payload["message_id"] == "m1"
