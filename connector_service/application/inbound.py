"""Shared by every tool that calls us: send one happening to each product connected to it."""

from __future__ import annotations

from connector_service.application.events import publish_event
from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService

SEEN_SECONDS = 3600


async def fan_out(
    *, settings: Settings, store: MetadataStoreService, queue: TaskQueueService,
    connector: str, account_id: str, seen: str, event_type: str, key: str, data: dict,
) -> None:
    token = await store.acquire_lock(f"{connector}-event:{seen}", SEEN_SECONDS)
    if token is None:
        return  # the tool is sending it again
    try:
        # Oldest first, so a later sign-in of the same account replaces an earlier one.
        newest = {
            (c.scope.product_id, c.reference): c
            for c in await store.find_connections(connector, account_id)
            if c.status == "connected"
        }
        for connection in newest.values():
            await publish_event(
                queue=queue, settings=settings, connection=connection,
                event_type=event_type, key=key, data=data,
            )
    except Exception:
        await store.release_lock(f"{connector}-event:{seen}", token)  # let the retry through
        raise


async def live_connections(*, settings: Settings, store: MetadataStoreService, connectors) -> list:
    """Accounts to look at: of products that take events, once for each account."""
    found = []
    for product_id, _webhook in settings.webhooks:
        # Oldest first, so a later sign-in of the same account replaces an earlier one.
        newest = {
            (c.connector, c.reference, c.account_label): c
            for c in await store.list_connections(Scope(product_id))
            if c.connector in connectors and c.status == "connected"
        }
        found += newest.values()
    return found
