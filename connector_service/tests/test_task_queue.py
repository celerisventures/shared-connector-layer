"""One set of rules, run against every task queue.

The in-memory queue always runs. The Atlas queue runs only when MONGODB_TEST_DB
is set (environment or connector_service/.env) next to MONGODB_URI.
"""

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest
from dotenv import dotenv_values

from connector_service.adapters.task_queue.atlas_task_queue import COLLECTION
from connector_service.adapters.task_queue.memory_task_queue import DEAD, DONE, LEASED, READY
from connector_service.config.settings import ENV_FILE

run = asyncio.run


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
    if not name.endswith("_test") or name == env.get("MONGODB_DB"):
        pytest.fail("MONGODB_TEST_DB must end in _test and differ from MONGODB_DB", pytrace=False)
    from pymongo import MongoClient

    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=10_000)
        client.admin.command("ping")
    except Exception:
        pytest.fail("Could not reach MongoDB", pytrace=False)
    return client[name]


@pytest.fixture(params=["memory", "atlas"])
def queue(request, clock):
    if request.param == "memory":
        from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue

        yield MemoryTaskQueue(now=clock)
        return

    database = atlas_database()
    from connector_service.adapters.task_queue.atlas_task_queue import AtlasTaskQueue

    database[COLLECTION].delete_many({})
    atlas = AtlasTaskQueue(database, now=clock)
    atlas.ensure_indexes()
    yield atlas
    database[COLLECTION].delete_many({})


def job_doc(queue, job_id):
    if hasattr(queue, "_jobs"):
        return queue._jobs[job_id]
    return queue._db[COLLECTION].find_one({"_id": job_id})


def test_enqueue_and_claim_returns_the_job(queue, clock):
    job_id = run(queue.enqueue("mail.deliver", {"n": 1}))
    job = run(queue.claim(["mail.deliver"], lease_seconds=30))
    assert job is not None
    assert (job.id, job.type, job.payload, job.attempts) == (job_id, "mail.deliver", {"n": 1}, 1)
    assert job_doc(queue, job_id)["status"] == LEASED


def test_one_job_cannot_be_claimed_twice(queue):
    run(queue.enqueue("mail.deliver", {}))
    first = run(queue.claim(["mail.deliver"], 30))
    second = run(queue.claim(["mail.deliver"], 30))
    assert first is not None
    assert second is None


def test_only_one_of_many_callers_claims_a_job(queue):
    run(queue.enqueue("mail.deliver", {}))

    async def race():
        return await asyncio.gather(*(queue.claim(["mail.deliver"], 30) for _ in range(10)))

    claimed = [job for job in run(race()) if job is not None]
    assert len(claimed) == 1
    assert claimed[0].attempts == 1


def test_a_crashed_workers_job_returns_after_its_lease(queue, clock):
    job_id = run(queue.enqueue("mail.deliver", {"x": 1}))
    first = run(queue.claim(["mail.deliver"], lease_seconds=60))
    assert first.id == job_id
    assert run(queue.claim(["mail.deliver"], 60)) is None

    clock.forward(seconds=59)
    assert run(queue.claim(["mail.deliver"], 60)) is None
    clock.forward(seconds=1)
    again = run(queue.claim(["mail.deliver"], 60))
    assert again is not None
    assert again.id == job_id
    assert again.attempts == 2
    assert again.payload == {"x": 1}


def test_complete_removes_the_job_from_the_ready_set(queue):
    run(queue.enqueue("mail.deliver", {}))
    job = run(queue.claim(["mail.deliver"], 30))
    run(queue.complete(job.id))
    assert job_doc(queue, job.id)["status"] == DONE
    assert run(queue.claim(["mail.deliver"], 30)) is None


def test_fail_with_retry_then_stop(queue, clock):
    job_id = run(queue.enqueue("mail.deliver", {}))
    job = run(queue.claim(["mail.deliver"], 30))
    run(queue.fail(job.id, "boom", retry_in_seconds=10))
    assert job_doc(queue, job_id)["status"] == READY
    assert run(queue.claim(["mail.deliver"], 30)) is None

    clock.forward(seconds=10)
    retried = run(queue.claim(["mail.deliver"], 30))
    assert retried is not None
    assert retried.attempts == 2
    run(queue.fail(retried.id, "boom", retry_in_seconds=None))
    assert job_doc(queue, job_id)["status"] == DEAD
    clock.forward(hours=1)
    assert run(queue.claim(["mail.deliver"], 30)) is None


def test_claim_filters_by_job_type_and_run_at(queue, clock):
    run(queue.enqueue("mail.deliver", {"a": 1}))
    later = run(
        queue.enqueue(
            "mail.deliver",
            {"a": 2},
            run_at=clock.now + timedelta(minutes=5),
        )
    )
    run(queue.enqueue("other", {"a": 3}))

    first = run(queue.claim(["mail.deliver"], lease_seconds=3600))
    assert first.payload == {"a": 1}
    assert run(queue.claim(["mail.deliver"], 3600)) is None
    run(queue.complete(first.id))
    clock.forward(minutes=5)
    second = run(queue.claim(["mail.deliver"], 30))
    assert second.id == later
    assert run(queue.claim(["other"], 30)).payload == {"a": 3}


def test_dedupe_key_returns_the_existing_active_job(queue):
    first = run(queue.enqueue("mail.deliver", {"n": 1}, dedupe_key="once"))
    second = run(queue.enqueue("mail.deliver", {"n": 2}, dedupe_key="once"))
    assert first == second
    job = run(queue.claim(["mail.deliver"], 30))
    assert job.payload == {"n": 1}
    run(queue.complete(job.id))
    third = run(queue.enqueue("mail.deliver", {"n": 3}, dedupe_key="once"))
    assert third != first
