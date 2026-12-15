"""Checks connected accounts for news and health, and delivers events. Run beside the app,
from the repository root:

    python -m connector_service.worker
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

from connector_service.adapters.whatsapp.matrix_sync import sync_enabled, sync_forever
from connector_service.application.bridge_login import finish_open_pairings

from connector_service.application.crm_events import queue_polls
from connector_service.application.events import DELIVER_JOB, MAX_ATTEMPTS, delivery_handler
from connector_service.application.job_handlers import build_handlers
from connector_service.application.jira_events import FETCH_JOB as JIRA_FETCH_JOB
from connector_service.application.jira_events import build_jira_fetch_handler, issue_watch_sweep
from connector_service.application.scheduler import run_once
from connector_service.application.calendar_events import calendar_sweep
from connector_service.application.connection_health import health_sweep
from connector_service.application.drive_events import drive_sweep
from connector_service.application.mail_events import mail_sweep
from connector_service.application.teams_events import (
    FETCH_ATTEMPTS,
    FETCH_JOB,
    build_teams_fetch_handler,
    watch_refresh_sweep,
)
from connector_service.config.registry import adapters, oauth_adapters
from connector_service.config.settings import Settings, load_settings
from connector_service.config.wiring import build_services
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService

log = logging.getLogger("connector_service")
IDLE_SECONDS = 1
CRM_POLL_SECONDS = 60
POLL_LEASE_SECONDS = 120
TEAMS_REFRESH_SECONDS = 600
JIRA_REFRESH_SECONDS = 3600


async def work_once(
    queue: TaskQueueService, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> bool:
    """Deliver one waiting event."""
    handlers = {DELIVER_JOB: delivery_handler(settings, transport=transport)}
    return await run_once(queue, handlers, max_attempts=MAX_ATTEMPTS)


def periodic(settings: Settings, store: MetadataStoreService, queue: TaskQueueService) -> list:
    """(every how many seconds, what to queue). The worker keeps the time, not the queue."""
    found = {"settings": settings, "store": store, "queue": queue}
    rounds = [
        (settings.mail_poll_interval_seconds, lambda: mail_sweep(**found)),
        (settings.calendar_poll_interval_seconds, lambda: calendar_sweep(**found)),
        (settings.drive_poll_interval_seconds, lambda: drive_sweep(**found)),
        (settings.connections_health_interval_seconds,
         lambda: health_sweep(store=store, queue=queue, batch=settings.connections_health_batch)),
        (TEAMS_REFRESH_SECONDS, lambda: watch_refresh_sweep(**found)),
        (JIRA_REFRESH_SECONDS, lambda: issue_watch_sweep(**found)),
    ]
    if settings.crm_polling:
        rounds.append((CRM_POLL_SECONDS, lambda: queue_polls(**found)))
    return rounds


async def queue_due(rounds: list, due: list[float], now: float) -> None:
    for index, (every, queue_it) in enumerate(rounds):
        if now >= due[index]:
            await queue_it()
            due[index] = now + every


async def _pair_forever(store, settings: Settings) -> None:
    from connector_service.config.registry import bridge_adapters

    while True:
        try:
            bridge = bridge_adapters.get("whatsapp", use_fake=False)
            await finish_open_pairings(store, bridge)
        except Exception as error:
            log.error("WhatsApp pairing check failed: %s", type(error).__name__)
        await asyncio.sleep(2)


async def run_forever(store, secrets, queue: TaskQueueService, settings: Settings) -> None:
    looks = build_handlers(
        settings=settings, store=store, secrets=secrets, queue=queue,
        adapters=adapters, oauth_adapters=oauth_adapters,
    )
    fetch = {
        FETCH_JOB: build_teams_fetch_handler(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            queue=queue,
        )
    }
    fetch[JIRA_FETCH_JOB] = build_jira_fetch_handler(
        settings=settings,
        store=store,
        secrets=secrets,
        adapters=adapters,
        oauth_adapters=oauth_adapters,
        queue=queue,
    )
    rounds = periodic(settings, store, queue)
    due = [0.0] * len(rounds)
    if not settings.use_fake_adapters and settings.mautrix_provisioning_url.strip():
        asyncio.create_task(_pair_forever(store, settings))
    if sync_enabled(settings):
        asyncio.create_task(sync_forever(settings, store, queue))
    while True:
        try:
            await queue_due(rounds, due, time.monotonic())
            delivered = await work_once(queue, settings)
            # One attempt: the next round looks again anyway.
            looked = await run_once(queue, looks, lease_seconds=POLL_LEASE_SECONDS, max_attempts=1)
            fetched = await run_once(
                queue, fetch, lease_seconds=POLL_LEASE_SECONDS, max_attempts=FETCH_ATTEMPTS
            )
            busy = delivered or looked or fetched
        except Exception as error:  # the database being away must not end the worker
            log.error("Worker could not do its round: %s", type(error).__name__)
            busy = False
        if not busy:
            await asyncio.sleep(IDLE_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    settings = load_settings()
    store, secrets, queue = build_services(settings)
    print("Connector worker running. Ctrl+C to stop.")
    try:
        asyncio.run(run_forever(store, secrets, queue, settings))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
