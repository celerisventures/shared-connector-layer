"""Slack telling us about a message, and the products hearing of it."""

import asyncio
import base64
import hashlib
import hmac
import json
import time

import httpx
import pytest

from connector_service.adapters.chat.slack_oauth import SlackOAuth
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.app import create_app
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope

run = asyncio.run
SIGNING = "slack-signing-secret-for-tests"
URL = "/v1/webhooks/slack"
MESSAGE = {"type": "message", "channel": "C1", "user": "U1", "text": "héllo", "ts": "1700000000.000100"}


class World:
    def __init__(self, signing=SIGNING, extra=None):
        products = ",".join(f"{p}:{hashlib.sha256(p.encode()).hexdigest()}" for p in ("voicelink", "memry"))
        env = {"APP_ENV": "test", "PRODUCTS": products, "SLACK_SIGNING_SECRET": signing}
        for p in ("VOICELINK", "MEMRY"):
            env[f"WEBHOOK_URL_{p}"] = f"http://{p.lower()}.test/events"
            env[f"WEBHOOK_SECRET_{p}"] = p[0] * 40
        env.update(extra or {})
        self.store = MemoryMetadataStore()
        self.queue = MemoryTaskQueue()
        secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.client = create_app(
            load_settings(env), store=self.store, secrets=secrets, queue=self.queue
        ).test_client()

    def connect(self, team="T1", product="voicelink", reference="customer-1", connector="slack"):
        return run(self.store.create_connection(Scope(product), connector, "Team", reference, team))

    def post(self, body, *, secret=SIGNING, age=0, signature=None):
        raw = json.dumps(body, ensure_ascii=False).encode()
        stamp = str(int(time.time()) - age)
        good = "v0=" + hmac.new(secret.encode(), f"v0:{stamp}:".encode() + raw, hashlib.sha256).hexdigest()
        return self.client.post(URL, data=raw, headers={
            "Content-Type": "application/json",
            "X-Slack-Request-Timestamp": stamp,
            "X-Slack-Signature": signature or good,
        })

    def queued(self):
        return [job["payload"] for job in self.queue._jobs.values()]


def callback(event=MESSAGE, team="T1", event_id="Ev1"):
    return {"type": "event_callback", "team_id": team, "event_id": event_id, "event": event}


@pytest.fixture
def world():
    return World()


def test_slacks_address_check_is_answered(world):
    response = world.post({"type": "url_verification", "challenge": "abc123"})
    assert (response.status_code, response.get_json()) == (200, {"challenge": "abc123"})


@pytest.mark.parametrize("how", [{"secret": "wrong"}, {"age": 600}, {"signature": "v0=é"}, {"signature": "x"}])
def test_a_bad_or_old_signature_is_refused(world, how):
    world.connect()
    assert world.post(callback(), **how).status_code == 401
    assert world.post({"type": "url_verification", "challenge": "c"}, **how).status_code == 401
    assert world.queued() == []


def test_without_a_signing_secret_nothing_is_accepted():
    world = World(signing="")
    assert world.post(callback(), secret="").status_code == 401


def test_a_message_reaches_each_product_connected_to_that_workspace(world):
    mine = world.connect()
    theirs = world.connect(product="memry", reference=None)
    world.connect(team="T2")
    world.connect(connector="hubspot")
    assert world.post(callback()).status_code == 200

    jobs = {job["product_id"]: job["event"] for job in world.queued()}
    assert len(world.queued()) == 2
    assert jobs["voicelink"]["connectionId"] == mine.id
    assert jobs["memry"]["connectionId"] == theirs.id
    assert jobs["voicelink"]["type"] == "message.received"
    assert jobs["voicelink"]["data"] == {
        "channelId": "C1", "userId": "U1", "text": "héllo", "ts": "1700000000.000100", "threadTs": None,
    }


def test_the_same_event_twice_is_queued_once(world):
    world.connect()
    world.post(callback())
    for job in world.queue._jobs.values():
        job["status"] = "done"  # already delivered when Slack sends it again
    assert world.post(callback()).status_code == 200
    assert len(world.queued()) == 1


def test_connecting_the_same_workspace_again_does_not_double_the_event(world):
    world.connect()
    newest = world.connect()
    other_customer = world.connect(reference="customer-2")
    world.post(callback())
    assert sorted(j["event"]["connectionId"] for j in world.queued()) == sorted([newest.id, other_customer.id])


def test_a_disconnected_account_gets_nothing(world):
    gone = world.connect()
    run(world.store.set_connection_status(gone.id, "disconnected"))
    world.post(callback())
    assert world.queued() == []


@pytest.mark.parametrize(
    "event",
    [
        {**MESSAGE, "bot_id": "B1"},  # bots, including our own message.send
        {**MESSAGE, "subtype": "message_changed"},
        {"type": "reaction_added", "user": "U1"},
    ],
)
def test_other_happenings_are_acknowledged_and_ignored(world, event):
    world.connect()
    assert world.post(callback(event)).status_code == 200
    assert world.queued() == []


def test_slack_is_asked_to_retry_if_queueing_fails(world):
    world.connect()
    working = world.queue.enqueue

    async def broken(*args, **kwargs):
        raise RuntimeError("database away")

    world.queue.enqueue = broken
    assert world.post(callback()).status_code == 500
    world.queue.enqueue = working
    assert world.post(callback()).status_code == 200
    assert len(world.queued()) == 1


def test_sign_in_remembers_the_slack_workspace():
    reply = {"ok": True, "access_token": "xoxb-x", "team": {"id": "T9", "name": "Nine"}}
    oauth = SlackOAuth("id", "secret", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))
    credential, label = run(oauth.exchange_code("code", "https://x.test/cb", None))
    assert (credential.account_id, label) == ("T9", "Nine")
