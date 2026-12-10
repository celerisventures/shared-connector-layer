"""Dev A review fixes: access check, handover refresh, renew due (1–3)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from connector_service.adapters.chat.fake_teams import FakeTeams
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.application.chat_watches import unwatch_channel, watch_channel
from connector_service.application.teams_events import fetch_message, refresh_watch
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.chat import ChannelWatch, Watcher
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job
from connector_service.ports.oauth_service import OAuthService

run = asyncio.run
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
TARGET = "11111111-1111-1111-1111-111111111111/19:general@thread.tacv2"
SECRET = "t" * 40


def settings():
    return load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": "voicelink:" + ("a" * 64),
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "TEAMS_WEBHOOK_SECRET": SECRET,
            "WEBHOOK_URL_VOICELINK": "https://product.example/events",
            "WEBHOOK_SECRET_VOICELINK": "s" * 32,
        }
    )


class MemorySecrets:
    def __init__(self, mapping: dict[str, OAuthCredential]):
        self.mapping = dict(mapping)

    async def get(self, connection_id: str):
        if connection_id not in self.mapping:
            raise ConnectorError("NEEDS_RECONNECT", "No credential")
        return self.mapping[connection_id]

    async def save(self, connection_id: str, credential):
        self.mapping[connection_id] = credential

    async def delete(self, connection_id: str):
        self.mapping.pop(connection_id, None)


class RefreshingOAuth(OAuthService):
    uses_pkce = False

    def __init__(self, new_token: str = "refreshed"):
        self.new_token = new_token
        self.refreshed = []

    def authorization_url(self, state, redirect_uri, code_challenge):
        return f"https://example/authorize?state={state}"

    async def exchange_code(self, code, redirect_uri, code_verifier):
        raise NotImplementedError

    async def refresh(self, credential: OAuthCredential) -> OAuthCredential:
        self.refreshed.append(credential.access_token)
        return OAuthCredential(
            self.new_token,
            refresh_token=credential.refresh_token or "r",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            account_id=credential.account_id,
        )

    async def revoke(self, credential):
        return None


def _oauth_registry(oauth: OAuthService) -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register("teams", real=lambda: oauth)
    return registry


def test_watch_rejects_caller_without_channel_access():
    store = MemoryMetadataStore()
    adapter = FakeTeams()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1"))
    c2 = run(store.create_connection(scope, "teams", "B", account_id="tenant-1"))
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    cred2 = OAuthCredential("t2", account_id="tenant-1")
    adapter.access["t1"] = {TARGET}
    adapter.access["t2"] = set()

    run(
        watch_channel(
            store=store, settings=cfg, connection=c1, credential=cred1, adapter=adapter, target=TARGET
        )
    )
    with pytest.raises(ConnectorError) as caught:
        run(
            watch_channel(
                store=store,
                settings=cfg,
                connection=c2,
                credential=cred2,
                adapter=adapter,
                target=TARGET,
            )
        )
    assert caught.value.code == "FORBIDDEN"
    watch = run(store.get_watch("tenant-1", TARGET))
    assert watch is not None
    assert len(watch.watchers) == 1
    assert watch.watchers[0].connection_id == c1.id


def test_delivery_publishes_only_to_watchers_who_can_fetch():
    store = MemoryMetadataStore()
    queue = MemoryTaskQueue()
    adapter = FakeTeams()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1", reference="ref-a"))
    c2 = run(store.create_connection(scope, "teams", "B", account_id="tenant-1", reference="ref-b"))
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    cred2 = OAuthCredential("t2", account_id="tenant-1")
    adapter.access["t1"] = {TARGET}
    adapter.access["t2"] = set()
    run(
        store.save_watch(
            ChannelWatch(
                "tenant-1",
                TARGET,
                "sub-1",
                NOW + timedelta(hours=1),
                c1.id,
                (
                    Watcher("voicelink", c1.id, "u1"),
                    Watcher("voicelink", c2.id, "u2"),
                ),
            )
        )
    )
    secrets = MemorySecrets({c1.id: cred1, c2.id: cred2})
    adapters = AdapterRegistry()
    adapters.register("teams", real=lambda: adapter, fake=lambda: adapter)
    oauth = _oauth_registry(RefreshingOAuth())

    run(
        fetch_message(
            settings=cfg,
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            queue=queue,
            job=Job(
                "j1",
                "teams.message.fetch",
                {
                    "subscription_id": "sub-1",
                    "target": TARGET,
                    "message_id": "m1",
                    "reply_id": None,
                },
                0,
            ),
        )
    )
    deliver = run(queue.claim(["event.deliver"], 30))
    assert deliver is not None
    assert deliver.payload["event"]["connectionId"] == c1.id
    assert run(queue.claim(["event.deliver"], 30)) is None


def test_handover_refreshes_new_owner_and_does_not_blame_caller():
    store = MemoryMetadataStore()
    adapter = FakeTeams()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1"))
    c2 = run(store.create_connection(scope, "teams", "B", account_id="tenant-1"))
    expired = OAuthCredential(
        "old-t2",
        refresh_token="r2",
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        account_id="tenant-1",
    )
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    adapter.access["t1"] = {TARGET}
    adapter.access["old-t2"] = {TARGET}
    adapter.access["fresh-t2"] = {TARGET}

    run(
        watch_channel(
            store=store, settings=cfg, connection=c1, credential=cred1, adapter=adapter, target=TARGET
        )
    )
    # Join as second watcher without creating another Graph sub.
    run(
        watch_channel(
            store=store,
            settings=cfg,
            connection=c2,
            credential=OAuthCredential("old-t2", account_id="tenant-1"),
            adapter=adapter,
            target=TARGET,
        )
    )
    secrets = MemorySecrets({c1.id: cred1, c2.id: expired})
    oauth_impl = RefreshingOAuth("fresh-t2")
    oauth = _oauth_registry(oauth_impl)

    run(
        unwatch_channel(
            store=store,
            secrets=secrets,
            settings=cfg,
            connection=c1,
            credential=cred1,
            adapter=adapter,
            target=TARGET,
            oauth_adapters=oauth,
        )
    )
    assert oauth_impl.refreshed == ["old-t2"]
    assert secrets.mapping[c2.id].access_token == "fresh-t2"
    c1_after = run(store.get_connection(scope, c1.id))
    assert c1_after is not None and c1_after.status == "connected"
    watch = run(store.get_watch("tenant-1", TARGET))
    assert watch is not None
    assert watch.owner_connection_id == c2.id
    assert len(watch.watchers) == 1


def test_failed_recreate_marks_watch_due_for_sweep():
    store = MemoryMetadataStore()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1"))
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    far = NOW + timedelta(days=2)
    run(
        store.save_watch(
            ChannelWatch(
                "tenant-1",
                TARGET,
                "sub-gone",
                far,
                c1.id,
                (Watcher("voicelink", c1.id, "u1"),),
            )
        )
    )

    class BrokenTeams(FakeTeams):
        async def renew(self, credential, subscription_id, expires_at):
            raise ConnectorError("NOT_FOUND", "Not found")

        async def subscribe(self, credential, target, notification_url, client_state, expires_at):
            raise ConnectorError("PROVIDER_ERROR", "Graph refused recreate")

    adapter = BrokenTeams()
    secrets = MemorySecrets({c1.id: cred1})
    adapters = AdapterRegistry()
    adapters.register("teams", real=lambda: adapter, fake=lambda: adapter)
    oauth = _oauth_registry(RefreshingOAuth())

    before = datetime.now(timezone.utc)
    run(
        refresh_watch(
            settings=cfg,
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth,
            job=Job(
                "j2",
                "teams.watch.refresh",
                {"tenant_id": "tenant-1", "target": TARGET, "lifecycle": "sweep"},
                0,
            ),
        )
    )
    watch = run(store.get_watch("tenant-1", TARGET))
    assert watch is not None
    assert watch.subscription_id == "sub-gone"
    assert watch.expires_at <= before + timedelta(minutes=2)


def test_retryable_fetch_error_retries_job_instead_of_skipping_watcher():
    store = MemoryMetadataStore()
    queue = MemoryTaskQueue()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1", reference="ref-a"))
    c2 = run(store.create_connection(scope, "teams", "B", account_id="tenant-1", reference="ref-b"))
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    cred2 = OAuthCredential("t2", account_id="tenant-1")

    class RateLimitedTeams(FakeTeams):
        async def get_message(self, credential, target, message_id, reply_id=None):
            if credential.access_token == "t1":
                raise ConnectorError("FORBIDDEN", "no access")
            raise ConnectorError("RATE_LIMITED", "slow down")

    adapter = RateLimitedTeams()
    run(
        store.save_watch(
            ChannelWatch(
                "tenant-1",
                TARGET,
                "sub-1",
                NOW + timedelta(hours=1),
                c1.id,
                (
                    Watcher("voicelink", c1.id, "u1"),
                    Watcher("voicelink", c2.id, "u2"),
                ),
            )
        )
    )
    secrets = MemorySecrets({c1.id: cred1, c2.id: cred2})
    adapters = AdapterRegistry()
    adapters.register("teams", real=lambda: adapter, fake=lambda: adapter)
    oauth = _oauth_registry(RefreshingOAuth())

    with pytest.raises(ConnectorError) as caught:
        run(
            fetch_message(
                settings=cfg,
                store=store,
                secrets=secrets,
                adapters=adapters,
                oauth_adapters=oauth,
                queue=queue,
                job=Job(
                    "j3",
                    "teams.message.fetch",
                    {
                        "subscription_id": "sub-1",
                        "target": TARGET,
                        "message_id": "m1",
                        "reply_id": None,
                    },
                    0,
                ),
            )
        )
    assert caught.value.code == "RATE_LIMITED"
    assert caught.value.retryable is True
    assert run(queue.claim(["event.deliver"], 30)) is None


def test_unwatch_succeeds_when_handover_fails():
    store = MemoryMetadataStore()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1"))
    c2 = run(store.create_connection(scope, "teams", "B", account_id="tenant-1"))
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    cred2 = OAuthCredential("t2", refresh_token="r2", account_id="tenant-1")
    adapter = FakeTeams()
    adapter.access["t1"] = {TARGET}
    adapter.access["t2"] = {TARGET}

    run(
        watch_channel(
            store=store, settings=cfg, connection=c1, credential=cred1, adapter=adapter, target=TARGET
        )
    )
    run(
        watch_channel(
            store=store, settings=cfg, connection=c2, credential=cred2, adapter=adapter, target=TARGET
        )
    )

    class ExplodingOAuth(RefreshingOAuth):
        async def refresh(self, credential):
            raise ConnectorError("PROVIDER_ERROR", "Graph down", retryable=True)

    # Force handover into the refresh path, then fail hard after due-mark would be needed.
    class BoomHandoverTeams(FakeTeams):
        async def subscribe(self, credential, target, notification_url, client_state, expires_at):
            raise ConnectorError("PROVIDER_ERROR", "cannot create", retryable=True)

        async def unsubscribe(self, credential, subscription_id):
            raise ConnectorError("PROVIDER_ERROR", "cannot delete", retryable=True)

    boom = BoomHandoverTeams()
    boom.access["t1"] = {TARGET}
    boom.access["t2"] = {TARGET}
    secrets = MemorySecrets(
        {
            c1.id: cred1,
            c2.id: OAuthCredential(
                "t2",
                refresh_token="r2",
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                account_id="tenant-1",
            ),
        }
    )
    oauth = _oauth_registry(ExplodingOAuth())

    result = run(
        unwatch_channel(
            store=store,
            secrets=secrets,
            settings=cfg,
            connection=c1,
            credential=cred1,
            adapter=boom,
            target=TARGET,
            oauth_adapters=oauth,
        )
    )
    assert result == {"target": TARGET, "watching": False}
    c1_after = run(store.get_connection(scope, c1.id))
    assert c1_after is not None and c1_after.status == "connected"
    watch = run(store.get_watch("tenant-1", TARGET))
    assert watch is not None
    assert all(w.connection_id != c1.id for w in watch.watchers)
    assert watch.owner_connection_id == c2.id
