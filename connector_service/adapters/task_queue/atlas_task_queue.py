"""Background jobs in MongoDB.

pymongo blocks, so every call runs in a thread. Leases are checked in the query;
a crashed worker's job becomes claimable again when `lease_expires_at` passes.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from connector_service.adapters.task_queue.memory_task_queue import ACTIVE, DEAD, DONE, LEASED, READY
from connector_service.core.jobs import Job
from connector_service.ports.task_queue_service import TaskQueueService

COLLECTION = "jobs"
KEEP_DONE_SECONDS = 7 * 24 * 3600  # polling makes a job a minute; failed ones are kept


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _job(doc: dict) -> Job:
    return Job(doc["_id"], doc["type"], doc["payload"], doc["attempts"])


class AtlasTaskQueue(TaskQueueService):
    def __init__(self, database: Database, now: Callable[[], datetime] = _utc_now) -> None:
        self._db = database
        self._now = now

    def ensure_indexes(self) -> None:
        """Call once at startup."""
        jobs = self._db[COLLECTION]
        jobs.create_index([("type", 1), ("status", 1), ("run_at", 1)])
        jobs.create_index("finished_at", expireAfterSeconds=KEEP_DONE_SECONDS)
        jobs.create_index(
            "dedupe_key",
            unique=True,
            partialFilterExpression={
                "status": {"$in": list(ACTIVE)},
                "dedupe_key": {"$type": "string"},
            },
        )

    async def enqueue(
        self,
        job_type: str,
        payload: dict,
        run_at: datetime | None = None,
        dedupe_key: str | None = None,
    ) -> str:
        def insert() -> str:
            jobs = self._db[COLLECTION]
            if dedupe_key is not None:
                existing = jobs.find_one(
                    {"dedupe_key": dedupe_key, "status": {"$in": list(ACTIVE)}}
                )
                if existing:
                    return existing["_id"]
            job_id = uuid.uuid4().hex
            when = run_at or self._now()
            when = when.replace(microsecond=when.microsecond // 1000 * 1000)
            doc = {
                "_id": job_id,
                "type": job_type,
                "payload": payload,
                "attempts": 0,
                "run_at": when,
                "status": READY,
                "lease_expires_at": None,
                "dedupe_key": dedupe_key,
                "last_error": None,
            }
            try:
                jobs.insert_one(doc)
            except DuplicateKeyError:
                existing = jobs.find_one(
                    {"dedupe_key": dedupe_key, "status": {"$in": list(ACTIVE)}}
                )
                if existing:
                    return existing["_id"]
                raise
            return job_id

        return await asyncio.to_thread(insert)

    async def claim(self, job_types: list[str], lease_seconds: int) -> Job | None:
        def take() -> dict | None:
            now = self._now()
            return self._db[COLLECTION].find_one_and_update(
                {
                    "type": {"$in": job_types},
                    "run_at": {"$lte": now},
                    "$or": [
                        {"status": READY},
                        {"status": LEASED, "lease_expires_at": {"$lte": now}},
                    ],
                },
                {
                    "$set": {
                        "status": LEASED,
                        "lease_expires_at": now + timedelta(seconds=lease_seconds),
                    },
                    "$inc": {"attempts": 1},
                },
                sort=[("run_at", 1), ("_id", 1)],
                return_document=ReturnDocument.AFTER,
            )

        doc = await asyncio.to_thread(take)
        return _job(doc) if doc else None

    async def complete(self, job_id: str) -> None:
        await asyncio.to_thread(
            self._db[COLLECTION].update_one,
            {"_id": job_id, "status": LEASED},
            {"$set": {"status": DONE, "lease_expires_at": None, "finished_at": self._now()}},
        )

    async def fail(self, job_id: str, error: str, retry_in_seconds: int | None) -> None:
        def update() -> None:
            if retry_in_seconds is None:
                self._db[COLLECTION].update_one(
                    {"_id": job_id, "status": LEASED},
                    {
                        "$set": {
                            "status": DEAD,
                            "lease_expires_at": None,
                            "last_error": error,
                        }
                    },
                )
                return
            self._db[COLLECTION].update_one(
                {"_id": job_id, "status": LEASED},
                {
                    "$set": {
                        "status": READY,
                        "lease_expires_at": None,
                        "last_error": error,
                        "run_at": self._now() + timedelta(seconds=retry_in_seconds),
                    }
                },
            )

        await asyncio.to_thread(update)
