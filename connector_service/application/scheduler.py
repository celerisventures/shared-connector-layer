"""Claim one job and run its handler. Used by background workers (B9+)."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job
from connector_service.ports.task_queue_service import TaskQueueService

log = logging.getLogger("connector_service")

Handler = Callable[[Job], Awaitable[None]]

DEFAULT_LEASE_SECONDS = 30
DEFAULT_MAX_ATTEMPTS = 5


def retry_delay_seconds(attempts: int) -> int:
    """1, 2, 4, 8, … capped at 5 minutes."""
    return min(60 * 5, 2 ** max(attempts - 1, 0))


async def run_once(
    queue: TaskQueueService,
    handlers: dict[str, Handler],
    *,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> bool:
    """Run at most one ready job. Returns True if a job was claimed."""
    if not handlers:
        return False
    job = await queue.claim(list(handlers), lease_seconds)
    if job is None:
        return False

    handler = handlers.get(job.type)
    if handler is None:
        await queue.fail(job.id, "no handler", None)
        return True

    try:
        await handler(job)
    except ConnectorError as error:
        reason = error.code
        log.error("Job %s (%s) failed: %s", job.id, job.type, reason)
        if job.attempts >= max_attempts:
            await queue.fail(job.id, reason, None)
        elif error.code == "RATE_LIMITED":
            delay = (
                error.retry_after_seconds
                if error.retry_after_seconds is not None
                else retry_delay_seconds(job.attempts)
            )
            await queue.fail(job.id, reason, delay)
        elif error.retryable:
            await queue.fail(job.id, reason, retry_delay_seconds(job.attempts))
        else:
            await queue.fail(job.id, reason, None)
        return True
    except Exception as error:
        # Message may hold secrets or vendor bodies: only the type name is stored.
        reason = type(error).__name__
        log.error("Job %s (%s) failed: %s", job.id, job.type, reason)
        if job.attempts >= max_attempts:
            await queue.fail(job.id, reason, None)
        else:
            await queue.fail(job.id, reason, retry_delay_seconds(job.attempts))
        return True

    await queue.complete(job.id)
    return True
