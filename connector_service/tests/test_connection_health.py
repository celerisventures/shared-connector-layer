"""B10: proactive health marks revoked accounts needs_attention."""

import asyncio
import base64
from datetime import datetime, timedelta, timezone

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.application.connection_health import (
    HEALTH_CHECK_JOB,
    check_connection,
    health_sweep,
)
from connector_service.config.registry import AdapterRegistry
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.oauth_service import OAuthService

run = asyncio.run
OWNER = Scope("voicelink")


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


class RevokingOAuth(OAuthService):
    uses_pkce = False

    def authorization_url(self, state, redirect_uri, code_challenge):
        return "https://example.test/auth"

    async def exchange_code(self, code, redirect_uri, code_verifier):
        raise NotImplementedError

    async def refresh(self, credential):
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Google")

    async def revoke(self, credential):
        return None


@pytest.fixture
def world():
    clock = Clock()
    store = MemoryMetadataStore(now=clock)
    # 32 zero bytes, base64
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    oauth = AdapterRegistry()
    oauth.register("gmail", real=RevokingOAuth)
    queue = MemoryTaskQueue(now=clock)
    return clock, store, secrets, oauth, queue


def test_revoked_refresh_marks_needs_attention_without_user_action(world):
    clock, store, secrets, oauth, _queue = world
    connection = run(store.create_connection(OWNER, "gmail", "user@example.com"))
    # Access token already due so get_credential refreshes.
    run(
        secrets.save(
            connection.id,
            OAuthCredential(
                "access",
                "refresh",
                expires_at=clock.now - timedelta(seconds=1),
            ),
        )
    )
    run(
        check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth,
            product_id="voicelink",
            connection_id=connection.id,
            use_fake=False,
        )
    )
    assert run(store.get_connection(OWNER, connection.id)).status == "needs_attention"


def test_disconnected_is_skipped(world):
    _clock, store, secrets, oauth, _queue = world
    connection = run(store.create_connection(OWNER, "gmail", "user@example.com"))
    run(store.set_connection_status(connection.id, "disconnected"))
    run(
        check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth,
            product_id="voicelink",
            connection_id=connection.id,
            use_fake=False,
        )
    )
    assert run(store.get_connection(OWNER, connection.id)).status == "disconnected"


def test_health_sweep_queues_checks(world):
    clock, store, _secrets, _oauth, queue = world
    first = run(store.create_connection(OWNER, "gmail", "a@example.com"))
    second = run(store.create_connection(OWNER, "slack", "b@example.com"))
    run(store.set_connection_status(second.id, "disconnected"))

    run(
        health_sweep(
            store=store,
            queue=queue,
            batch=10,
        )
    )
    jobs = list(queue._jobs.values())
    check_jobs = [j for j in jobs if j["type"] == HEALTH_CHECK_JOB]
    assert len(check_jobs) == 1
    assert check_jobs[0]["payload"]["connection_id"] == first.id


def test_a_revoked_jira_account_is_marked(world, monkeypatch):
    _clock, store, secrets, oauth, _queue = world
    connection = run(store.create_connection(OWNER, "jira", "acme.atlassian.net"))
    run(secrets.save(connection.id, OAuthCredential(
        "access", "refresh", instance_url="https://api.atlassian.com/ex/jira/cloud-1")))
    asked = []

    async def refused(method, path, **_):
        asked.append((method, path))
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Jira")

    monkeypatch.setattr("connector_service.adapters.issues.jira_api.call_jira", refused)
    run(check_connection(
        store=store, secrets=secrets, oauth_adapters=oauth,
        product_id=OWNER.product_id, connection_id=connection.id, use_fake=False,
    ))
    assert asked == [("GET", "myself")]
    assert run(store.get_connection(OWNER, connection.id)).status == "needs_attention"
