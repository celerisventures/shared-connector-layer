"""Watching Jira projects: one webhook per connection."""

import asyncio
import base64
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from connector_service.adapters.issues.fake_issues import FakeIssues
from connector_service.adapters.issues.jira_issues import JiraIssues
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.application import issue_actions  # noqa: F401  (registers the hook)
from connector_service.application import issue_watches
from connector_service.application.disconnect import disconnect
from connector_service.application.jira_events import (
    REFRESH_JOB,
    build_jira_refresh_handlers,
    issue_watch_sweep,
)
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
ME = OAuthCredential(
    "t", instance_url="https://api.atlassian.com/ex/jira/fake-site", account_id="fake-site"
)
URL = "https://tunnel.example/v1/webhooks/jira"


class World:
    def __init__(self, public="https://tunnel.example"):
        env = {"APP_ENV": "test", "PRODUCTS": "voicelink:" + "a" * 64, "PUBLIC_BASE_URL": public}
        self.settings = load_settings(env)
        self.store = MemoryMetadataStore()
        self.jira = FakeIssues()

    def connection(self):
        return run(self.store.create_connection(
            Scope("voicelink"), "jira", "fake.atlassian.net", account_id="fake-site"))

    def watch(self, connection, key):
        return run(issue_watches.watch_project(
            store=self.store, settings=self.settings, connection=connection,
            credential=ME, adapter=self.jira, key=key))

    def unwatch(self, connection, key):
        return run(issue_watches.unwatch_project(
            store=self.store, settings=self.settings, connection=connection,
            credential=ME, adapter=self.jira, key=key))

    def watched(self, connection):
        return run(issue_watches.list_watched(store=self.store, connection=connection))

    def record(self, connection):
        return run(self.store.get_issue_watch(connection.id))


def test_two_projects_share_one_webhook():
    world = World()
    connection = world.connection()
    assert world.watch(connection, "FAKE") == {"projectKey": "FAKE", "watching": True}
    world.watch(connection, "DEMO")
    record = world.record(connection)
    assert world.jira.webhooks == {record.webhook_id: (URL, ("DEMO", "FAKE"))}
    assert (record.site_id, record.site_host, record.user_id) == (
        "fake-site", "fake.atlassian.net", "fake-user")
    assert world.watched(connection) == {"projects": ["DEMO", "FAKE"]}


def test_watching_twice_changes_nothing():
    world = World()
    connection = world.connection()
    world.watch(connection, "FAKE")
    before = dict(world.jira.webhooks)
    world.watch(connection, "FAKE")
    assert world.jira.webhooks == before


def test_unwatching_narrows_then_removes_the_webhook():
    world = World()
    connection = world.connection()
    world.watch(connection, "FAKE")
    world.watch(connection, "DEMO")
    assert world.unwatch(connection, "DEMO") == {"projectKey": "DEMO", "watching": False}
    [(_, projects)] = world.jira.webhooks.values()
    assert projects == ("FAKE",)
    world.unwatch(connection, "FAKE")
    world.unwatch(connection, "FAKE")  # repeat-safe
    assert (world.jira.webhooks, world.record(connection)) == ({}, None)
    assert world.watched(connection) == {"projects": []}


def test_an_unknown_project_registers_nothing():
    world = World()
    with pytest.raises(ConnectorError) as caught:
        world.watch(world.connection(), "NOPE")
    assert (caught.value.code, world.jira.webhooks) == ("NOT_FOUND", {})


def test_no_public_address_is_an_error():
    world = World(public="")
    with pytest.raises(ConnectorError) as caught:
        world.watch(world.connection(), "FAKE")
    assert caught.value.code == "INTERNAL_ERROR"


def test_leftover_webhooks_are_cleared():
    world = World()
    world.jira.webhooks = {str(n): (URL, ("FAKE",)) for n in range(900, 905)}
    connection = world.connection()
    world.watch(connection, "FAKE")
    assert list(world.jira.webhooks) == [world.record(connection).webhook_id]


def test_a_sixth_connection_of_one_account_is_refused():
    world = World()
    five = [world.connection() for _ in range(5)]
    for connection in five:
        world.watch(connection, "FAKE")
    with pytest.raises(ConnectorError) as caught:
        world.watch(world.connection(), "FAKE")
    assert caught.value.code == "FORBIDDEN"
    # An account at the limit can still change what an existing connection watches.
    world.watch(five[0], "DEMO")
    assert world.record(five[0]).projects == ("DEMO", "FAKE")
    assert len(world.jira.webhooks) == 5


def test_the_real_calls_to_register_list_refresh_and_delete():
    seen = []
    replies = [
        {"webhookRegistrationResult": [{"createdWebhookId": 1000}]},
        {"values": [{"id": 1000}], "isLast": True},
        {"expirationDate": "2027-01-20T10:00:00.000+0000"},
        None,
    ]

    def handle(request):
        seen.append(request)
        body = replies.pop(0)
        return httpx.Response(202) if body is None else httpx.Response(200, json=body)

    jira = JiraIssues(transport=httpx.MockTransport(handle))
    made = run(jira.register_webhook(ME, URL, ("DEMO", "FAKE")))
    assert made.id == "1000"
    assert run(jira.list_webhooks(ME)) == ["1000"]
    assert run(jira.refresh_webhook(ME, "1000")).year == 2027
    run(jira.delete_webhook(ME, "1000"))
    sent = json.loads(seen[0].content)
    assert sent["url"] == URL
    assert sent["webhooks"][0]["jqlFilter"] == 'project IN ("DEMO","FAKE")'
    assert sorted(sent["webhooks"][0]["events"]) == sorted([
        "jira:issue_created", "jira:issue_updated", "jira:issue_deleted",
        "comment_created", "comment_updated", "comment_deleted"])
    assert [(r.method, r.url.path.rsplit("/3/", 1)[1]) for r in seen] == [
        ("POST", "webhook"), ("GET", "webhook"), ("PUT", "webhook/refresh"), ("DELETE", "webhook")]
    assert json.loads(seen[3].content) == {"webhookIds": [1000]}


def test_a_refused_registration_is_an_error():
    reply = {"webhookRegistrationResult": [{"errors": ["SECRET-DETAIL"]}]}
    jira = JiraIssues(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))
    with pytest.raises(ConnectorError) as caught:
        run(jira.register_webhook(ME, URL, ("FAKE",)))
    assert caught.value.code == "PROVIDER_ERROR"
    assert "SECRET-DETAIL" not in caught.value.message


# renewal and disconnect


class Running(World):
    """World plus the worker's and the disconnect's view of it."""

    def __init__(self):
        super().__init__()
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.adapters = AdapterRegistry()
        self.adapters.register("jira", real=lambda: self.jira)
        self.queue = MemoryTaskQueue()

    def connection(self):
        made = super().connection()
        run(self.secrets.save(made.id, ME))
        return made

    def expire_in(self, connection, **amount):
        when = datetime.now(timezone.utc) + timedelta(**amount)
        run(self.store.save_issue_watch(replace(self.record(connection), expires_at=when)))

    def renew(self):
        run(issue_watch_sweep(settings=self.settings, store=self.store, queue=self.queue))
        handlers = build_jira_refresh_handlers(
            settings=self.settings, store=self.store, secrets=self.secrets,
            adapters=self.adapters, oauth_adapters=AdapterRegistry(),
        )
        jobs = 0
        while job := run(self.queue.claim([REFRESH_JOB], 30)):
            run(handlers[job.type](job))
            run(self.queue.complete(job.id))
            jobs += 1
        return jobs

    def disconnect(self, connection):
        return run(disconnect(
            store=self.store, secrets=self.secrets, oauth_adapters=AdapterRegistry(),
            scope=Scope("voicelink"), connection_id=connection.id,
            settings=self.settings, adapters=self.adapters,
        ))


def test_a_webhook_near_expiry_is_extended():
    world = Running()
    connection = world.connection()
    world.watch(connection, "FAKE")
    assert world.renew() == 0  # 30 days left
    world.expire_in(connection, days=6)
    before = world.record(connection)
    assert world.renew() == 1
    after = world.record(connection)
    assert after.webhook_id == before.webhook_id
    assert after.expires_at - datetime.now(timezone.utc) > timedelta(days=29)


def test_a_missing_webhook_is_registered_again():
    world = Running()
    connection = world.connection()
    world.watch(connection, "FAKE")
    old = world.record(connection).webhook_id
    world.jira.webhooks.clear()
    world.expire_in(connection, days=1)
    world.renew()
    record = world.record(connection)
    assert record.webhook_id != old
    assert world.jira.webhooks == {record.webhook_id: (URL, ("FAKE",))}


def test_an_account_needing_attention_is_left_alone():
    world = Running()
    connection = world.connection()
    world.watch(connection, "FAKE")
    world.jira.webhooks.clear()
    world.expire_in(connection, days=1)
    run(world.store.set_connection_status(connection.id, "needs_attention"))
    world.renew()
    assert world.jira.webhooks == {}


def test_disconnect_removes_the_webhook_and_record():
    world = Running()
    connection = world.connection()
    world.watch(connection, "FAKE")
    assert world.disconnect(connection)["status"] == "disconnected"
    assert (world.jira.webhooks, world.record(connection)) == ({}, None)


def test_disconnect_still_works_when_jira_fails():
    world = Running()
    connection = world.connection()
    world.watch(connection, "FAKE")

    async def broken(*_):
        raise ConnectorError("PROVIDER_ERROR", "down")

    world.jira.delete_webhook = broken
    assert world.disconnect(connection)["status"] == "disconnected"
    assert world.record(connection) is None


def test_webhooks_we_do_not_know_are_left_alone_below_the_limit():
    # They may belong to another deployment that shares the Atlassian app.
    world = World()
    world.jira.webhooks = {"900": (URL, ("FAKE",))}
    world.watch(world.connection(), "FAKE")
    assert "900" in world.jira.webhooks


def test_the_account_stays_locked_while_jira_is_slow():
    now = [datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)]
    world = World()
    world.store = MemoryMetadataStore(now=lambda: now[0])
    register = world.jira.register_webhook
    stolen = []

    async def slow(*args):
        now[0] += timedelta(seconds=150)  # several calls, each near its timeout
        stolen.append(await world.store.acquire_lock(
            issue_watches.lock_name("fake-site", "fake-user"), 10))
        return await register(*args)

    world.jira.register_webhook = slow
    world.watch(world.connection(), "FAKE")
    assert stolen == [None]
