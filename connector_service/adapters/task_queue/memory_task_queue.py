"""Background jobs held in memory, for tests. Lost on restart."""

from __future__ import annotations

import copy
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from connector_service.core.jobs import Job
from connector_service.ports.task_queue_service import TaskQueueService

READY = "ready"
LEASED = "leased"
DONE = "done"
DEAD = "dead"
ACTIVE = (READY, LEASED)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MemoryTaskQueue(TaskQueueService):
    def __init__(self, now: Callable[[], datetime] = _utc_now) -> None:
        self._now = now
        self._guard = threading.Lock()
        self._jobs: dict[str, dict] = {}

    def _claimable(self, job: dict, job_types: list[str], now: datetime) -> bool:
        if job["type"] not in job_types or job["run_at"] > now:
            return False
        if job["status"] == READY:
            return True
        return (
            job["status"] == LEASED
            and job["lease_expires_at"] is not None
            and job["lease_expires_at"] <= now
        )

    async def enqueue(
        self,
        job_type: str,
        payload: dict,
        run_at: datetime | None = None,
        dedupe_key: str | None = None,
    ) -> str:
        with self._guard:
            if dedupe_key is not None:
                for job in self._jobs.values():
                    if job["dedupe_key"] == dedupe_key and job["status"] in ACTIVE:
                        return job["id"]
            job_id = uuid.uuid4().hex
            self._jobs[job_id] = {
                "id": job_id,
                "type": job_type,
                "payload": copy.deepcopy(payload),
                "attempts": 0,
                "run_at": run_at or self._now(),
                "status": READY,
                "lease_expires_at": None,
                "dedupe_key": dedupe_key,
                "last_error": None,
            }
            return job_id

    async def claim(self, job_types: list[str], lease_seconds: int) -> Job | None:
        with self._guard:
            now = self._now()
            candidates = [
                job
                for job in self._jobs.values()
                if self._claimable(job, job_types, now)
            ]
            if not candidates:
                return None
            candidates.sort(key=lambda job: (job["run_at"], job["id"]))
            job = candidates[0]
            job["status"] = LEASED
            job["lease_expires_at"] = now + timedelta(seconds=lease_seconds)
            job["attempts"] += 1
            return Job(job["id"], job["type"], copy.deepcopy(job["payload"]), job["attempts"])

    async def complete(self, job_id: str) -> None:
        with self._guard:
            job = self._jobs.get(job_id)
            if job and job["status"] == LEASED:
                job["status"] = DONE
                job["lease_expires_at"] = None

    async def fail(self, job_id: str, error: str, retry_in_seconds: int | None) -> None:
        with self._guard:
            job = self._jobs.get(job_id)
            if not job or job["status"] != LEASED:
                return
            job["last_error"] = error
            job["lease_expires_at"] = None
            if retry_in_seconds is None:
                job["status"] = DEAD
                return
            job["status"] = READY
            job["run_at"] = self._now() + timedelta(seconds=retry_in_seconds)
