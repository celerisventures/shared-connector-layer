"""Background job handlers registered with the scheduler (B8 / B9 / B10 / BX1)."""

from __future__ import annotations

from connector_service.application.calendar_events import build_calendar_handlers
from connector_service.application.connection_health import (
    HEALTH_CHECK_JOB,
    check_connection,
)
from connector_service.application.drive_events import build_drive_handlers
from connector_service.application.crm_events import POLL_JOB, poll_handler
from connector_service.application.jira_events import build_jira_refresh_handlers
from connector_service.application.mail_events import build_mail_handlers
from connector_service.application.scheduler import Handler
from connector_service.application.teams_events import build_teams_refresh_handlers
from connector_service.config.registry import AdapterRegistry
from connector_service.config.registry import adapters as default_adapters
from connector_service.config.settings import Settings
from connector_service.core.jobs import Job
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService


def build_handlers(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    queue: TaskQueueService,
    oauth_adapters: AdapterRegistry,
    adapters: AdapterRegistry | None = None,
) -> dict[str, Handler]:
    adapter_registry = adapters if adapters is not None else default_adapters

    async def on_health_check(job: Job) -> None:
        product_id = str(job.payload.get("product_id") or "")
        connection_id = str(job.payload.get("connection_id") or "")
        if not product_id or not connection_id:
            return
        await check_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            product_id=product_id,
            connection_id=connection_id,
            use_fake=settings.use_fake_adapters,
        )

    return {
        HEALTH_CHECK_JOB: on_health_check,
        POLL_JOB: poll_handler(
            settings=settings, store=store, secrets=secrets, queue=queue,
            adapters=adapter_registry, oauth_adapters=oauth_adapters,
        ),
        **build_mail_handlers(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapter_registry,
            oauth_adapters=oauth_adapters,
            queue=queue,
        ),
        **build_calendar_handlers(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapter_registry,
            oauth_adapters=oauth_adapters,
            queue=queue,
        ),
        **build_drive_handlers(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapter_registry,
            oauth_adapters=oauth_adapters,
            queue=queue,
        ),
        **build_jira_refresh_handlers(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapter_registry,
            oauth_adapters=oauth_adapters,
        ),
        **build_teams_refresh_handlers(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapter_registry,
            oauth_adapters=oauth_adapters,
            queue=queue,
        ),
    }
