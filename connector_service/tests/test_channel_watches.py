"""Channel watch records in the memory store (T4) and shared subscription (T5)."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from connector_service.adapters.chat.fake_teams import FakeTeams
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.application.chat_watches import unwatch_channel, watch_channel
from connector_service.core.chat import ChannelWatch, Watcher
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.config.settings import load_settings

run = asyncio.run
NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)
TARGET = "11111111-1111-1111-1111-111111111111/19:general@thread.tacv2"
SECRET = "t" * 40


def settings():
    return load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": "voicelink:" + ("a" * 64),
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "TEAMS_WEBHOOK_SECRET": SECRET,
        }
    )


def test_memory_store_round_trips_a_watch():
    store = MemoryMetadataStore()
    watch = ChannelWatch(
        "tenant-1",
        TARGET,
        "sub-1",
        NOW + timedelta(hours=1),
        "c1",
        (Watcher("voicelink", "c1", "u1"),),
    )
    run(store.save_watch(watch))
    assert run(store.get_watch("tenant-1", TARGET)) == watch
    assert run(store.find_watch_by_subscription("sub-1")) == watch
    assert run(store.list_watches()) == [watch]
    run(store.delete_watch("tenant-1", TARGET))
    assert run(store.get_watch("tenant-1", TARGET)) is None


def test_two_connections_share_one_subscription():
    store = MemoryMetadataStore()
    adapter = FakeTeams()
    cfg = settings()
    scope = Scope("voicelink")
    c1 = run(store.create_connection(scope, "teams", "A", account_id="tenant-1"))
    c2 = run(store.create_connection(scope, "teams", "B", account_id="tenant-1"))
    cred1 = OAuthCredential("t1", account_id="tenant-1")
    cred2 = OAuthCredential("t2", account_id="tenant-1")

    class Secrets:
        async def get(self, connection_id):
            return cred2 if connection_id == c2.id else cred1

    first = run(
        watch_channel(
            store=store, settings=cfg, connection=c1, credential=cred1, adapter=adapter, target=TARGET
        )
    )
    second = run(
        watch_channel(
            store=store, settings=cfg, connection=c2, credential=cred2, adapter=adapter, target=TARGET
        )
    )
    assert first["watching"] and second["watching"]
    watch = run(store.get_watch("tenant-1", TARGET))
    assert watch is not None
    assert len(watch.watchers) == 2
    assert len(adapter._subscriptions) == 1
    run(
        unwatch_channel(
            store=store,
            secrets=Secrets(),
            settings=cfg,
            connection=c1,
            credential=cred1,
            adapter=adapter,
            target=TARGET,
        )
    )
    watch = run(store.get_watch("tenant-1", TARGET))
    assert watch is not None
    assert len(watch.watchers) == 1
    run(
        unwatch_channel(
            store=store,
            secrets=Secrets(),
            settings=cfg,
            connection=c2,
            credential=cred2,
            adapter=adapter,
            target=TARGET,
        )
    )
    assert run(store.get_watch("tenant-1", TARGET)) is None
    assert adapter._subscriptions == {}
