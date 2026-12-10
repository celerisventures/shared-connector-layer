from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from connector_service.core.jobs import Job


class TaskQueueService(ABC):
    """Background jobs with leases and retries."""

    @abstractmethod
    async def enqueue(
        self,
        job_type: str,
        payload: dict,
        run_at: datetime | None = None,
        dedupe_key: str | None = None,
    ) -> str: ...

    @abstractmethod
    async def claim(self, job_types: list[str], lease_seconds: int) -> Job | None: ...

    @abstractmethod
    async def complete(self, job_id: str) -> None: ...

    @abstractmethod
    async def fail(self, job_id: str, error: str, retry_in_seconds: int | None) -> None: ...
