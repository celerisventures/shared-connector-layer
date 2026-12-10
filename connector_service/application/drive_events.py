"""Poll gdrive and emit drive.fileChanged events (BX1). Never include file bytes."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from connector_service.application.credentials import get_credential, marking_refusals, usable
from connector_service.application.events import publish_event
from connector_service.application.inbound import live_connections
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.core.drive import DriveFile
from connector_service.core.jobs import Job
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

DRIVE_POLL_JOB = "drive.poll"
DRIVE_CURSOR = "drive.sync"
DRIVE_CONNECTORS = frozenset({"gdrive"})


def _parse_watermark(raw: str | None) -> datetime | None:
    if not raw:
        return None
    when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _file_payload(file: DriveFile) -> dict:
    # Metadata only — content is never part of change events.
    return asdict(file)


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
    now: datetime | None = None,
) -> None:
    clock = now or datetime.now(timezone.utc)
    connection = await store.get_connection(Scope(product_id), connection_id)
    if connection is None or connection.status != "connected":
        return
    if connection.connector not in DRIVE_CONNECTORS:
        return

    usable(connection)
    files = adapters.get(connection.connector, use_fake=use_fake)
    async with marking_refusals(store, connection):
        credential = await get_credential(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            connection=connection,
        )
        watermark = _parse_watermark(await store.get_cursor(connection_id, DRIVE_CURSOR))
        if watermark is None:
            await store.set_cursor(connection_id, DRIVE_CURSOR, clock.isoformat())
            return

        page = await files.list_files(credential, page_token=None, limit=50, query=None)
        newest = watermark
        while True:
            for file in page.items:
                modified = file.modified_at
                if modified is None or modified <= watermark:
                    continue
                await publish_event(
                    queue=queue, settings=settings, connection=connection,
                    event_type="drive.fileChanged", key=f"{file.id}:{modified.isoformat()}", data=_file_payload(file),
                )
                if modified > newest:
                    newest = modified
            if not page.next_page_token:
                break
            page = await files.list_files(
                credential, page_token=page.next_page_token, limit=50, query=None
            )

        if newest > watermark:
            await store.set_cursor(connection_id, DRIVE_CURSOR, newest.isoformat())
        else:
            await store.set_cursor(connection_id, DRIVE_CURSOR, clock.isoformat())


async def drive_sweep(
    *, settings: Settings, store: MetadataStoreService, queue: TaskQueueService
) -> None:
    for connection in await live_connections(settings=settings, store=store, connectors=DRIVE_CONNECTORS):
        await queue.enqueue(
            DRIVE_POLL_JOB,
            {"product_id": connection.scope.product_id, "connection_id": connection.id},
            dedupe_key=f"drive.poll:{connection.id}",
        )


def build_drive_handlers(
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
        )

    return {
        DRIVE_POLL_JOB: on_poll,
    }
