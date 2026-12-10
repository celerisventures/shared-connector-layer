"""The scheduler claims a job, runs a handler, and completes or fails it."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from connector_service.adapters.task_queue.memory_task_queue import DEAD, DONE, MemoryTaskQueue
from connector_service.application.scheduler import retry_delay_seconds, run_once
from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job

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


@pytest.fixture
def queue(clock):
    return MemoryTaskQueue(now=clock)


def test_run_once_completes_a_successful_job(queue):
    seen = []

    async def handle(job: Job):
        seen.append(job.payload)

    job_id = run(queue.enqueue("demo", {"ok": True}))
    assert run(run_once(queue, {"demo": handle})) is True
    assert seen == [{"ok": True}]
    assert queue._jobs[job_id]["status"] == DONE
    assert run(run_once(queue, {"demo": handle})) is False


def test_run_once_retries_then_stops(queue, clock):
    async def always_fails(job: Job):
        raise RuntimeError("vendor said no")

    job_id = run(queue.enqueue("demo", {}))
    assert run(run_once(queue, {"demo": always_fails}, max_attempts=3)) is True
    assert queue._jobs[job_id]["status"] == "ready"
    assert queue._jobs[job_id]["last_error"] == "RuntimeError"

    clock.forward(seconds=retry_delay_seconds(1))
    assert run(run_once(queue, {"demo": always_fails}, max_attempts=3)) is True
    clock.forward(seconds=retry_delay_seconds(2))
    assert run(run_once(queue, {"demo": always_fails}, max_attempts=3)) is True
    assert queue._jobs[job_id]["status"] == DEAD
    assert queue._jobs[job_id]["attempts"] == 3
    clock.forward(hours=1)
    assert run(run_once(queue, {"demo": always_fails}, max_attempts=3)) is False


def test_retry_delay_backs_off():
    assert [retry_delay_seconds(n) for n in (1, 2, 3, 4, 10)] == [1, 2, 4, 8, 300]


def test_rate_limited_uses_vendor_retry_after(queue, clock):
    async def limited(job: Job):
        raise ConnectorError("RATE_LIMITED", "slow", retry_after_seconds=45)

    job_id = run(queue.enqueue("demo", {}))
    assert run(run_once(queue, {"demo": limited}, max_attempts=3)) is True
    assert queue._jobs[job_id]["status"] == "ready"
    assert queue._jobs[job_id]["last_error"] == "RATE_LIMITED"
    # Vendor asked for 45s, not exponential 1s.
    assert queue._jobs[job_id]["run_at"] == clock.now + timedelta(seconds=45)


def test_non_retryable_connector_error_is_dead(queue):
    async def bad(job: Job):
        raise ConnectorError("FORBIDDEN", "no")

    job_id = run(queue.enqueue("demo", {}))
    assert run(run_once(queue, {"demo": bad}, max_attempts=5)) is True
    assert queue._jobs[job_id]["status"] == DEAD
    assert queue._jobs[job_id]["last_error"] == "FORBIDDEN"
