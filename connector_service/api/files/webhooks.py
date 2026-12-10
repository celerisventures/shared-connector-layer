"""Files / drive event webhooks (future)."""

from __future__ import annotations

from flask import Blueprint

from connector_service.config.settings import Settings
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService


def files_webhook_blueprint(
    settings: Settings, *, store: MetadataStoreService | None, queue: TaskQueueService | None
) -> Blueprint:
    return Blueprint("files_webhooks", __name__, url_prefix="/v1/webhooks")
