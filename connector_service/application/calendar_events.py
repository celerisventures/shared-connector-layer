"""Poll gcalendar and emit calendar.updated events (BX1)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from connector_service.application.credentials import get_credential, marking_refusals, usable
from connector_service.application.events import publish_event
from connector_service.application.inbound import live_connections
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.calendar import CalendarEvent, EventFilter
from connector_service.core.connections import Scope
from connector_service.core.jobs import Job
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

CALENDAR_POLL_JOB = "calendar.poll"
CALENDAR_CURSOR = "calendar.sync"
CALENDAR_CONNECTORS = frozenset({"gcalendar"})


def _parse_watermark(raw: str | None) -> datetime | None:
    if not raw:
        return None
    when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _event_payload(event: CalendarEvent) -> dict:
    return asdict(event)


async def poll_connection(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    queue: TaskQueueService,
    settings: Settings,
    product_id: str,
    connection_id: str,
    use_fake: bool,
    lookback_seconds: int,
    now: datetime | None = None,
) -> None:
    clock = now or datetime.now(timezone.utc)
    connection = await store.get_connection(Scope(product_id), connection_id)
    if connection is None or connection.status != "connected":
        return
    if connection.connector not in CALENDAR_CONNECTORS:
        return

    usable(connection)
    calendar = adapters.get(connection.connector, use_fake=use_fake)
    async with marking_refusals(store, connection):
        credential = await get_credential(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            connection=connection,
        )
        watermark = _parse_watermark(await store.get_cursor(connection_id, CALENDAR_CURSOR))
        # First poll: establish watermark only (same idea as mail cursor=None).
        if watermark is None:
            await store.set_cursor(connection_id, CALENDAR_CURSOR, clock.isoformat())
            return

        after = min(watermark, clock) - timedelta(seconds=lookback_seconds)
        page = await calendar.list_events(
            credential,
            EventFilter(after=after),
            page_token=None,
            limit=50,
        )
        newest = watermark
        while True:
            for event in page.items:
                if event.updated_at <= watermark:
                    continue
                await publish_event(
                    queue=queue, settings=settings, connection=connection,
                    event_type="calendar.updated", key=f"{event.id}:{event.updated_at.isoformat()}", data=_event_payload(event),
                )
                if event.updated_at > newest:
                    newest = event.updated_at
            if not page.next_page_token:
                break
            page = await calendar.list_events(
                credential,
                EventFilter(after=after),
                page_token=page.next_page_token,
                limit=50,
            )

        if newest > watermark:
            await store.set_cursor(connection_id, CALENDAR_CURSOR, newest.isoformat())
        else:
            await store.set_cursor(connection_id, CALENDAR_CURSOR, clock.isoformat())


async def calendar_sweep(
    *, settings: Settings, store: MetadataStoreService, queue: TaskQueueService
) -> None:
    for connection in await live_connections(settings=settings, store=store, connectors=CALENDAR_CONNECTORS):
        await queue.enqueue(
            CALENDAR_POLL_JOB,
            {"product_id": connection.scope.product_id, "connection_id": connection.id},
            dedupe_key=f"calendar.poll:{connection.id}",
        )


def build_calendar_handlers(
    *,
    settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    queue: TaskQueueService,
):
    async def on_poll(job: Job) -> None:
        product_id = str(job.payload.get("product_id") or "")
        connection_id = str(job.payload.get("connection_id") or "")
        if not product_id or not connection_id:
            return
        await poll_connection(
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            queue=queue,
            settings=settings,
            product_id=product_id,
            connection_id=connection_id,
            use_fake=settings.use_fake_adapters,
            lookback_seconds=settings.calendar_poll_lookback_seconds,
        )

    return {
        CALENDAR_POLL_JOB: on_poll,
    }
