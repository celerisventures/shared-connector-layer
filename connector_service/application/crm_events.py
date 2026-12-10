"""Asking each CRM what changed, and turning that into events.

Each look covers (last point, now - SETTLE]. The delay gives the vendor's search time to
include recent changes, so nothing is skipped and nothing is sent twice. The point only
moves once every event in the window is queued. Deleted records are not reported.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from connector_service.application.credentials import get_credential, marking_refusals
from connector_service.application.events import publish_event
from connector_service.application.inbound import live_connections
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

log = logging.getLogger("connector_service")

POLL_JOB = "crm.poll"
CRM_CONNECTORS = ("hubspot", "salesforce")
KINDS = ("contact", "deal")
SETTLE = timedelta(seconds=60)


async def queue_polls(*, settings: Settings, store: MetadataStoreService, queue: TaskQueueService) -> None:
    for connection in await live_connections(settings=settings, store=store, connectors=CRM_CONNECTORS):
        await queue.enqueue(
            POLL_JOB,
            {"product_id": connection.scope.product_id, "connection_id": connection.id},
            dedupe_key=f"{POLL_JOB}:{connection.id}",
        )


async def poll(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    queue: TaskQueueService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    scope: Scope,
    connection_id: str,
    now: datetime | None = None,
) -> None:
    connection = await store.get_connection(scope, connection_id)
    if connection is None or connection.status != "connected":
        return
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    for kind in KINDS:
        name = f"crm.{kind}"
        last = await store.get_cursor(connection.id, name)
        if last is None:  # events start now; what is already there is not news
            await store.set_cursor(connection.id, name, now.isoformat())
            continue
        since, until = datetime.fromisoformat(last), now - SETTLE
        if until <= since:
            continue
        try:
            adapter = adapters.get(connection.connector, use_fake=settings.use_fake_adapters)
            credential = await get_credential(
                store=store, secrets=secrets, oauth_adapters=oauth_adapters, connection=connection
            )
            page_token = None
            while True:
                async with marking_refusals(store, connection):
                    page = await adapter.list_changes(credential, kind, since, until, page_token)
                for change in page.items:
                    action = "created" if change.created_at > since else "updated"
                    await publish_event(
                        queue=queue, settings=settings, connection=connection,
                        event_type=f"{kind}.{action}",
                        key=f"{change.record.id}:{change.updated_at.isoformat()}",
                        data=asdict(change.record),
                    )
                page_token = page.next_page_token
                if page_token is None:
                    break
        except ConnectorError as error:
            # The next look starts from the same point, so there is nothing to retry here.
            log.warning("Looking for %s changes failed: %s", kind, error.code)
            return
        await store.set_cursor(connection.id, name, until.isoformat())


def poll_handler(**services):
    async def handle(job: Job) -> None:
        await poll(
            scope=Scope(job.payload["product_id"]), connection_id=job.payload["connection_id"], **services
        )

    return handle
