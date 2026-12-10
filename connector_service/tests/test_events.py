"""Events queued for a product, signed, delivered, retried and given up on."""

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.task_queue.memory_task_queue import DEAD, DONE, MemoryTaskQueue
from connector_service.application.events import (
    MAX_ATTEMPTS,
    SIGNATURE_HEADER,
    publish_event,
    verify_signature,
)
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.worker import queue_due, work_once

run = asyncio.run
SECRETS = {"voicelink": "v" * 40, "memry": "m" * 40}
URLS = {"voicelink": "http://voicelink.test/events", "memry": "http://memry.test/events"}


def env(**extra):
    products = ",".join(f"{p}:{hashlib.sha256(p.encode()).hexdigest()}" for p in ("voicelink", "memry", "quiet-app"))
    values = {"APP_ENV": "test", "PRODUCTS": products}
    for product in SECRETS:
        values[f"WEBHOOK_URL_{product.upper()}"] = URLS[product]
        values[f"WEBHOOK_SECRET_{product.upper()}"] = SECRETS[product]
    return {**values, **extra}


class World:
    def __init__(self):
        self.settings = load_settings(env())
        self.now = datetime.now(timezone.utc)
        self.store = MemoryMetadataStore()
        self.queue = MemoryTaskQueue(now=lambda: self.now)
        self.received, self.reply = [], lambda request: httpx.Response(204)

        def handle(request):
            self.received.append(request)
            return self.reply(request)

        self.transport = httpx.MockTransport(handle)

    def connection(self, product="voicelink", reference="customer-1"):
        return run(self.store.create_connection(Scope(product), "slack", "Test", reference))

    def publish(self, connection, key="msg-1", data=None):
        return run(publish_event(
            queue=self.queue, settings=self.settings, connection=connection,
            event_type="test.ping", key=key, data=data or {"text": "héllo"},
        ))

    def work(self):
        return run(work_once(self.queue, self.settings, transport=self.transport))


@pytest.fixture
def world():
    return World()


def test_each_product_gets_only_its_own_event_signed_with_its_own_secret(world):
    mine, theirs = world.connection("voicelink"), world.connection("memry", None)
    world.publish(mine)
    world.publish(theirs)
    while world.work():
        pass

    assert sorted(str(r.url) for r in world.received) == sorted(URLS.values())
    for request in world.received:
        product = request.url.host.split(".")[0]
        body = request.content
        header = request.headers[SIGNATURE_HEADER]
        assert verify_signature(SECRETS[product], body, header)
        other = "memry" if product == "voicelink" else "voicelink"
        assert not verify_signature(SECRETS[other], body, header)
        event = json.loads(body)
        connection = mine if product == "voicelink" else theirs
        assert (event["connectionId"], event["reference"]) == (connection.id, connection.reference)
        assert (event["type"], event["connector"], event["data"]) == ("test.ping", "slack", {"text": "héllo"})
        assert event["id"] and event["createdAt"]


def test_a_changed_or_old_request_does_not_verify(world):
    world.publish(world.connection())
    world.work()
    [request] = world.received
    header, secret = request.headers[SIGNATURE_HEADER], SECRETS["voicelink"]
    assert not verify_signature(secret, request.content + b" ", header)
    assert not verify_signature(secret, request.content, header, now=datetime.now(timezone.utc).timestamp() + 600)
    assert not verify_signature(secret, request.content, "nonsense")


def test_the_same_happening_keeps_its_id_and_is_not_queued_twice(world):
    connection = world.connection()
    assert world.publish(connection) == world.publish(connection)
    assert len(world.queue._jobs) == 1
    world.work()
    world.publish(connection)  # again, after delivery
    world.work()
    first, second = (json.loads(r.content)["id"] for r in world.received)
    assert first == second


def test_a_product_without_a_webhook_gets_nothing_queued(world):
    assert world.publish(world.connection("quiet-app")) is None
    assert world.queue._jobs == {}


@pytest.mark.parametrize("status", [302, 400, 500])
def test_anything_but_success_is_retried_then_kept_as_failed(world, status):
    world.reply = lambda request: httpx.Response(status, headers={"Location": "http://elsewhere.test/"})
    world.publish(world.connection())
    for _ in range(MAX_ATTEMPTS):
        assert world.work()
        world.now += timedelta(minutes=5)
    assert not world.work()
    [job] = world.queue._jobs.values()
    assert (job["status"], job["attempts"]) == (DEAD, MAX_ATTEMPTS)
    assert len(world.received) == MAX_ATTEMPTS  # the redirect was never followed


def test_a_product_that_comes_back_gets_the_event(world):
    def down(request):
        raise httpx.ConnectError("down")

    world.reply = down
    world.publish(world.connection())
    world.work()
    world.reply = lambda request: httpx.Response(200)
    world.now += timedelta(seconds=5)
    assert world.work()
    assert [j["status"] for j in world.queue._jobs.values()] == [DONE]


@pytest.mark.parametrize(
    "change",
    [
        {"WEBHOOK_SECRET_VOICELINK": ""},
        {"WEBHOOK_URL_VOICELINK": ""},
        {"WEBHOOK_SECRET_VOICELINK": "short"},
        {"WEBHOOK_URL_VOICELINK": "ftp://x.test/"},
        {"APP_ENV": "production"},  # plain http
    ],
)
def test_a_half_or_unsafe_webhook_setup_does_not_start(change):
    with pytest.raises(RuntimeError, match="WEBHOOK"):
        load_settings(env(**change))


def test_secrets_are_not_shown_with_the_settings():
    assert "v" * 40 not in repr(load_settings(env()))


def test_the_worker_repeats_its_rounds(world):
    ran = []

    async def look():
        ran.append(1)

    due = [0.0]
    for now in (0, 30, 61, 122):
        run(queue_due([(60, look)], due, now))
    assert len(ran) == 3
