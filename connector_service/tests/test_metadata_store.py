"""One set of rules, run against every metadata store.

The in-memory store always runs. The Atlas store runs only when MONGODB_TEST_DB
is set (environment or connector_service/.env) next to MONGODB_URI.
"""

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest
from dotenv import dotenv_values

from connector_service.config.settings import ENV_FILE
from connector_service.core.connections import Scope

OWNER = Scope("voicelink")


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def forward(self, **amount):
        self.now += timedelta(**amount)


@pytest.fixture
def clock():
    return Clock()


def atlas_database():
    env = {**dotenv_values(ENV_FILE), **os.environ}
    uri, name = env.get("MONGODB_URI"), env.get("MONGODB_TEST_DB")
    if not uri or not name:
        pytest.skip("Atlas not tried: set MONGODB_URI and MONGODB_TEST_DB")
    # These tests delete what they find, so never the service's own database.
    if not name.endswith("_test") or name == env.get("MONGODB_DB"):
        pytest.fail("MONGODB_TEST_DB must end in _test and differ from MONGODB_DB", pytrace=False)
    from pymongo import MongoClient

    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=10_000)
        client.admin.command("ping")
    except Exception as error:  # the details could hold the connection string
        pytest.fail(f"Could not reach Atlas: {type(error).__name__}", pytrace=False)
    return client[name]


@pytest.fixture(params=["memory", "atlas"])
def store(request, clock):
    if request.param == "memory":
        from connector_service.adapters.metadata_store.memory_metadata_store import (
            MemoryMetadataStore,
        )

        yield MemoryMetadataStore(now=clock)
        return

    database = atlas_database()
    from connector_service.adapters.metadata_store.atlas_metadata_store import (
        COLLECTIONS,
        AtlasMetadataStore,
    )

    def empty():
        for name in COLLECTIONS:
            database[name].delete_many({})

    empty()
    atlas = AtlasMetadataStore(database, now=clock)
    atlas.ensure_indexes()
    yield atlas
    empty()


run = asyncio.run


def connect(store, scope=OWNER, connector="slack", label="Test workspace"):
    return run(store.create_connection(scope, connector, label))


# connections


def test_a_new_connection_can_be_read_back(store, clock):
    made = connect(store)
    assert made.id
    assert (made.scope, made.connector, made.status) == (OWNER, "slack", "connected")
    assert (made.account_label, made.created_at) == ("Test workspace", clock.now)
    assert run(store.get_connection(OWNER, made.id)) == made


def test_another_product_gets_nothing(store):
    made = connect(store)
    other = Scope("memry")
    assert run(store.get_connection(other, made.id)) is None
    assert run(store.list_connections(other)) == []


def test_unknown_connection_is_none(store):
    assert run(store.get_connection(OWNER, "nope")) is None


def test_list_shows_only_this_products_connections_oldest_first(store, clock):
    first = connect(store)
    clock.forward(seconds=1)
    second = connect(store, connector="hubspot")
    connect(store, Scope("memry"))
    assert run(store.list_connections(OWNER)) == [first, second]


def test_status_can_change(store):
    made = connect(store)
    run(store.set_connection_status(made.id, "needs_attention", "token revoked"))
    assert run(store.get_connection(OWNER, made.id)).status == "needs_attention"


def test_unknown_status_is_refused(store):
    made = connect(store)
    with pytest.raises(ValueError):
        run(store.set_connection_status(made.id, "broken"))


# OAuth state


def test_oauth_state_works_once(store):
    run(store.save_oauth_state("s1", {"product_id": "voicelink"}, ttl_seconds=600))
    assert run(store.consume_oauth_state("s1")) == {"product_id": "voicelink"}
    assert run(store.consume_oauth_state("s1")) is None


def test_oauth_state_does_not_work_after_expiry(store, clock):
    run(store.save_oauth_state("s1", {"a": 1}, ttl_seconds=600))
    clock.forward(seconds=600)
    assert run(store.consume_oauth_state("s1")) is None


def test_unknown_oauth_state_is_none(store):
    assert run(store.consume_oauth_state("never-saved")) is None


# secrets


def test_secret_can_be_saved_replaced_and_deleted(store):
    assert run(store.get_secret("c1")) is None
    run(store.put_secret("c1", "v1:aaa"))
    run(store.put_secret("c1", "v1:bbb"))
    run(store.put_secret("c2", "v1:ccc"))
    assert run(store.get_secret("c1")) == "v1:bbb"
    run(store.delete_secret("c1"))
    assert run(store.get_secret("c1")) is None
    assert run(store.get_secret("c2")) == "v1:ccc"


# locks


def test_a_held_lock_cannot_be_taken_again(store):
    assert run(store.acquire_lock("refresh:c1", 30))
    assert run(store.acquire_lock("refresh:c1", 30)) is None
    assert run(store.acquire_lock("refresh:c2", 30))


def test_a_released_lock_can_be_taken_again(store):
    token = run(store.acquire_lock("a", 30))
    run(store.release_lock("a", token))
    assert run(store.acquire_lock("a", 30))


def test_an_expired_lock_can_be_taken_and_the_old_holder_cannot_release_it(store, clock):
    old = run(store.acquire_lock("a", 30))
    clock.forward(seconds=30)
    new = run(store.acquire_lock("a", 30))
    assert new and new != old
    run(store.release_lock("a", old))
    assert run(store.acquire_lock("a", 30)) is None


def test_only_one_of_many_callers_gets_a_lock(store):
    async def race():
        return await asyncio.gather(*(store.acquire_lock("a", 30) for _ in range(10)))

    assert len([token for token in run(race()) if token]) == 1


# audit


def test_audit_accepts_an_entry(store):
    run(store.add_audit(OWNER, "c1", "message.send", "ok"))


# idempotency (storage only; nothing enforces it until task B7)


def reserve(store, fingerprint="f1", key="k1", connection_id="c1", action="message.send"):
    return run(store.reserve_idempotency(connection_id, action, key, fingerprint))


def test_first_reservation_is_new_and_the_second_is_running(store):
    assert reserve(store).state == "new"
    assert reserve(store).state == "running"


def test_the_same_key_with_another_request_is_a_conflict(store):
    reserve(store)
    assert reserve(store, fingerprint="f2").state == "conflict"


def test_keys_are_separate_per_connection_and_action(store):
    reserve(store)
    assert reserve(store, connection_id="c2").state == "new"
    assert reserve(store, action="email.send").state == "new"
    assert reserve(store, key="k2").state == "new"


@pytest.mark.parametrize("status, result", [("done", {"message_id": "m1"}), ("unknown", None)])
def test_a_finished_reservation_reports_how_it_ended(store, status, result):
    reserve(store)
    run(store.finish_idempotency("c1", "message.send", "k1", status, result))
    record = reserve(store)
    assert (record.state, record.result) == (status, result)


def test_finishing_with_another_status_is_refused(store):
    reserve(store)
    with pytest.raises(ValueError):
        run(store.finish_idempotency("c1", "message.send", "k1", "running", None))


def test_a_key_is_forgotten_after_24_hours(store, clock):
    reserve(store)
    clock.forward(hours=23, minutes=59)
    assert reserve(store).state == "running"
    clock.forward(minutes=1)
    assert reserve(store, fingerprint="f2").state == "new"


def test_only_one_of_many_callers_reserves_a_key(store):
    async def race():
        return await asyncio.gather(
            *(store.reserve_idempotency("c1", "message.send", "k1", "f1") for _ in range(10))
        )

    assert sorted(record.state for record in run(race())) == ["new"] + ["running"] * 9


# cursors


def test_cursor_is_kept_per_connection_and_name(store):
    assert run(store.get_cursor("c1", "leave")) is None
    run(store.set_cursor("c1", "leave", "10"))
    run(store.set_cursor("c1", "leave", "11"))
    run(store.set_cursor("c2", "leave", "99"))
    assert run(store.get_cursor("c1", "leave")) == "11"
    assert run(store.get_cursor("c1", "mail")) is None


def test_the_products_reference_is_kept(store):
    made = run(store.create_connection(OWNER, "slack", "Test workspace", "customer-1"))
    assert made.reference == "customer-1"
    assert run(store.get_connection(OWNER, made.id)) == made


# Jira project watches


def issue_watch(connection_id="c1", webhook_id="1000", host="acme.atlassian.net"):
    from connector_service.core.issues import IssueWatch

    return IssueWatch(
        connection_id, "voicelink", "cloud-1", host, "u1", webhook_id, ("DEMO", "FAKE"),
        datetime(2027, 1, 1, tzinfo=timezone.utc),
    )


def test_an_issue_watch_is_saved_found_and_deleted(store):
    run(store.save_issue_watch(issue_watch()))
    run(store.save_issue_watch(issue_watch("c2", "1000", "beta.atlassian.net")))
    assert run(store.get_issue_watch("c1")) == issue_watch()
    # Webhook ids repeat across sites, so both are needed.
    assert run(store.find_issue_watches("1000", "acme.atlassian.net")) == [issue_watch()]
    assert run(store.find_issue_watches("1000", "other.atlassian.net")) == []
    assert len(run(store.list_issue_watches())) == 2
    run(store.delete_issue_watch("c1"))
    assert run(store.get_issue_watch("c1")) is None
