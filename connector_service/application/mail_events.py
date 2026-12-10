"""Poll mail connectors and emit mail.received events (B9)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from connector_service.application.credentials import get_credential, marking_refusals, usable
from connector_service.application.events import publish_event
from connector_service.application.inbound import live_connections
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Connection, Scope
from connector_service.core.email import EmailFilter, EmailMessage
from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

MAIL_POLL_JOB = "mail.poll"
MAIL_CURSOR = "mail.sync"
MAIL_CONNECTORS = frozenset({"gmail", "outlook"})


async def _enqueue_messages(
    queue: TaskQueueService, *, settings: Settings, connection: Connection, messages: list[EmailMessage]
) -> None:
    for message in messages:
        # Attachment bytes are never on EmailMessage; only metadata.
        await publish_event(
            queue=queue, settings=settings, connection=connection,
            event_type="mail.received", key=message.id, data=asdict(message),
        )


async def _recover_expired_cursor(
    *,
    mail,
    credential,
    queue: TaskQueueService,
    store: MetadataStoreService,
    settings: Settings,
    connection: Connection,
    overlap_seconds: int,
    now: datetime,
) -> None:
    """Overlap search, then bootstrap a fresh sync cursor (no old-mail import)."""
    after = now - timedelta(seconds=overlap_seconds)
    page = await mail.list_messages(
        credential,
        EmailFilter(after=after),
        page_token=None,
        limit=50,
    )
    await _enqueue_messages(
        queue,
        settings=settings,
        connection=connection,
        messages=page.items,
    )
    while page.next_page_token:
        page = await mail.list_messages(
            credential,
            EmailFilter(after=after),
            page_token=page.next_page_token,
            limit=50,
        )
        await _enqueue_messages(
            queue,
            settings=settings,
            connection=connection,
            messages=page.items,
        )

    bootstrap = await mail.list_new(credential, cursor=None, page_token=None)
    if bootstrap.next_cursor:
        await store.set_cursor(connection.id, MAIL_CURSOR, bootstrap.next_cursor)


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
    overlap_seconds: int,
    now: datetime | None = None,
) -> None:
    clock = now or datetime.now(timezone.utc)
    connection = await store.get_connection(Scope(product_id), connection_id)
    if connection is None or connection.status != "connected":
        return
    if connection.connector not in MAIL_CONNECTORS:
        return

    usable(connection)
    mail = adapters.get(connection.connector, use_fake=use_fake)
    async with marking_refusals(store, connection):
        credential = await get_credential(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            connection=connection,
        )
        cursor = await store.get_cursor(connection_id, MAIL_CURSOR)
        try:
            page = await mail.list_new(credential, cursor=cursor, page_token=None)
        except ConnectorError as error:
            if error.code == "CURSOR_EXPIRED":
                await _recover_expired_cursor(
                    mail=mail,
                    credential=credential,
                    queue=queue,
                    store=store,
                    settings=settings,
                    connection=connection,
                    overlap_seconds=overlap_seconds,
                    now=clock,
                )
                return
            raise

        await _enqueue_messages(
            queue,
            settings=settings,
            connection=connection,
            messages=page.messages,
        )
        while page.next_page_token:
            page = await mail.list_new(
                credential, cursor=cursor, page_token=page.next_page_token
            )
            await _enqueue_messages(
                queue,
                settings=settings,
                connection=connection,
                messages=page.messages,
            )

        # Cursor moves only after every page's events are queued.
        if page.next_cursor:
            await store.set_cursor(connection_id, MAIL_CURSOR, page.next_cursor)


async def mail_sweep(
    *, settings: Settings, store: MetadataStoreService, queue: TaskQueueService
) -> None:
    for connection in await live_connections(settings=settings, store=store, connectors=MAIL_CONNECTORS):
        await queue.enqueue(
            MAIL_POLL_JOB,
            {"product_id": connection.scope.product_id, "connection_id": connection.id},
            dedupe_key=f"mail.poll:{connection.id}",
        )


def build_mail_handlers(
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
            overlap_seconds=settings.mail_overlap_seconds,
        )

    return {
        MAIL_POLL_JOB: on_poll,
    }
