"""Jira calling us: checked, matched to watches, re-read and delivered."""

import asyncio
import base64
import hashlib
import hmac
import json
import time
from dataclasses import replace

import pytest

from connector_service.adapters.issues.fake_issues import FakeIssues
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.app import create_app
from connector_service.application.events import DELIVER_JOB
from connector_service.application.jira_events import (
    FETCH_JOB,
    build_jira_fetch_handler,
    signed_by_jira,
)
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.issues import IssueWatch

run = asyncio.run
SECRET = "jira-client-secret"
HOST = "acme.atlassian.net"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def token(secret=SECRET, alg="HS256", **claims):
    head = b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    signature = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"Bearer {head}.{body}.{'' if alg == 'none' else b64(signature)}"


def change(event="jira:issue_updated", key="FAKE-1", webhook_ids=(1000,), host=HOST, **extra):
    return {
        "webhookEvent": event,
        "matchedWebhookIds": list(webhook_ids),
        "user": {"accountId": "someone-else"},
        "issue": {"id": "1", "key": key, "self": f"https://{host}/rest/api/2/issue/1"},
        "changelog": {"items": [
            {"field": "status", "fromString": "To Do", "toString": "Done"}]},
        **extra,
    }


class World:
    def __init__(self, user="fake-user", projects=("FAKE",)):
        self.settings = load_settings({
            "APP_ENV": "test",
            "PRODUCTS": "voicelink:" + "a" * 64,
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "JIRA_CLIENT_SECRET": SECRET,
            "WEBHOOK_URL_VOICELINK": "http://voicelink.test/events",
            "WEBHOOK_SECRET_VOICELINK": "v" * 40,
        })
        self.store = MemoryMetadataStore()
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.queue = MemoryTaskQueue()
        self.jira = FakeIssues()
        self.adapters = AdapterRegistry()
        self.adapters.register("jira", real=lambda: self.jira)
        self.client = create_app(
            self.settings, store=self.store, secrets=self.secrets, queue=self.queue
        ).test_client()
        self.connection = run(self.store.create_connection(
            Scope("voicelink"), "jira", HOST, "customer-1", "cloud-1"))
        run(self.secrets.save(self.connection.id, OAuthCredential(
            "t", instance_url="https://api.atlassian.com/ex/jira/cloud-1")))
        run(self.store.save_issue_watch(IssueWatch(
            self.connection.id, "voicelink", "cloud-1", HOST, user, "1000", projects, None)))

    def post(self, body, auth=None, delivery="d-1"):
        return self.client.post(
            "/v1/webhooks/jira", json=body,
            headers={"Authorization": token() if auth is None else auth,
                     "X-Atlassian-Webhook-Identifier": delivery},
        )

    def work(self):
        """Run waiting fetch jobs, then return the events queued for delivery."""
        handler = build_jira_fetch_handler(
            settings=self.settings, store=self.store, secrets=self.secrets,
            adapters=self.adapters, oauth_adapters=AdapterRegistry(), queue=self.queue,
        )
        while job := run(self.queue.claim([FETCH_JOB], 30)):
            run(handler(job))
            run(self.queue.complete(job.id))
        events = []
        while job := run(self.queue.claim([DELIVER_JOB], 30)):
            events.append(job.payload["event"])
            run(self.queue.complete(job.id))
        return events

    def deliver(self, body, **kwargs):
        assert self.post(body, **kwargs).status_code == 200
        return self.work()


@pytest.mark.parametrize(
    "auth",
    [
        "",
        "Bearer a.b.c",
        "Bearer nonsense",
        token(secret="wrong"),
        token(alg="none"),
        token(exp=time.time() - 3600),
    ],
)
def test_a_bad_token_is_refused_and_queues_nothing(auth):
    world = World()
    assert world.post(change(), auth=auth).status_code == 401
    assert run(world.queue.claim([FETCH_JOB], 30)) is None


def test_a_token_in_time_is_accepted_and_no_secret_accepts_nothing():
    assert signed_by_jira(SECRET, token(exp=time.time() + 60))
    assert not signed_by_jira("", token(secret=""))


def test_a_watched_change_is_delivered():
    [event] = World().deliver(change())
    assert (event["type"], event["connector"], event["reference"]) == (
        "issue.updated", "jira", "customer-1")
    assert event["data"] == {
        "issueKey": "FAKE-1", "issueId": "1", "projectKey": "FAKE",
        "summary": "A made-up issue", "status": "To Do", "assigneeId": None,
        "actorId": "someone-else",
        "changes": [{"field": "status", "from": "To Do", "to": "Done"}],
        "commentId": None, "text": None,
        "url": f"https://{HOST}/browse/FAKE-1", "fromConnectedUser": False,
    }


def test_the_connected_users_own_change_is_marked():
    [event] = World(user="someone-else").deliver(change())
    assert event["data"]["fromConnectedUser"] is True


def test_a_comment_brings_its_text():
    body = change("comment_created", comment={"id": "100", "author": {"accountId": "u2"}})
    del body["user"]
    [event] = World().deliver(body)
    assert (event["type"], event["data"]["commentId"], event["data"]["text"],
            event["data"]["actorId"]) == ("comment.created", "100", "A made-up comment", "u2")


def test_an_unreadable_issue_sends_nothing():
    assert World().deliver(change(key="FAKE-99")) == []


@pytest.mark.parametrize(
    "body, kind",
    [
        (change("jira:issue_deleted", key="FAKE-99"), "issue.deleted"),
        (change("comment_deleted", comment={"id": "100"}), "comment.deleted"),
    ],
)
def test_a_deletion_carries_ids_only(body, kind):
    [event] = World().deliver(body)
    data = event["data"]
    assert event["type"] == kind
    assert (data["summary"], data["status"], data["text"], data["assigneeId"]) == (None,) * 4
    assert data["issueKey"] == body["issue"]["key"]


def test_a_deleted_comment_on_an_unreadable_issue_sends_nothing():
    assert World().deliver(change("comment_deleted", key="FAKE-99", comment={"id": "1"})) == []


@pytest.mark.parametrize(
    "body",
    [
        change(host="beta.atlassian.net"),  # the same webhook id on another site
        change(webhook_ids=(2000,)),
        change(key="DEMO-1"),  # a project no longer watched
        change(key="../../x"),
        change("jira:version_released"),
        {"webhookEvent": "jira:issue_updated"},
    ],
)
def test_what_is_not_watched_sends_nothing(body):
    assert World().deliver(body) == []


def test_a_repeated_delivery_makes_one_event():
    world = World()
    assert len(world.deliver(change())) == 1
    assert world.deliver(change()) == []  # after the first was handled
    assert len(world.deliver(change(), delivery="d-2")) == 1


def test_a_disconnected_account_gets_nothing():
    world = World()
    run(world.store.set_connection_status(world.connection.id, "disconnected"))
    assert world.deliver(change()) == []


def test_a_temporary_failure_is_retried():
    world = World()

    async def busy(*_):
        raise ConnectorError("RATE_LIMITED", "slow down")

    world.jira.get_issue = busy
    world.post(change())
    with pytest.raises(ConnectorError):
        world.work()


def gateway_change(cloud_id):
    body = change()
    body["issue"]["self"] = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/2/issue/1"
    return body


def test_an_address_through_atlassians_gateway_is_matched_by_site_id():
    assert len(World().deliver(gateway_change("cloud-1"))) == 1
    assert World().deliver(gateway_change("cloud-2")) == []


def test_unwatching_stops_an_event_already_waiting():
    world = World()
    world.post(change())
    record = run(world.store.get_issue_watch(world.connection.id))
    run(world.store.save_issue_watch(replace(record, projects=("DEMO",))))
    assert world.work() == []


@pytest.mark.parametrize("name", ["issue_commented", "issue_comment_edited", "issue_comment_deleted"])
def test_the_issue_update_jira_adds_for_a_comment_is_dropped(name):
    body = change(issue_event_type_name=name)
    del body["changelog"]
    assert World().deliver(body) == []


def test_a_comment_made_with_a_change_keeps_the_update():
    assert len(World().deliver(change(issue_event_type_name="issue_commented"))) == 1
