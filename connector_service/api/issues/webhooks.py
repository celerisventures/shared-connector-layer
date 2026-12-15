"""Where Jira calls us. No product secret: the call carries a token we check."""

from __future__ import annotations

import hashlib
import json

from flask import Blueprint, jsonify, request

from connector_service.application.jira_events import receive_jira, signed_by_jira
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService


def issues_webhook_blueprint(
    settings: Settings, *, store: MetadataStoreService | None, queue: TaskQueueService | None
) -> Blueprint:
    webhooks = Blueprint("issues_webhooks", __name__, url_prefix="/v1/webhooks")

    @webhooks.post("/jira")
    async def jira():
        if not signed_by_jira(settings.jira_client_secret, request.headers.get("Authorization", "")):
            raise ConnectorError("UNAUTHORIZED", "Bad signature")
        raw = request.get_data()
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        if store is None or queue is None:
            raise RuntimeError("No metadata store or task queue is set up")
        if isinstance(body, dict):
            delivery = request.headers.get("X-Atlassian-Webhook-Identifier") or hashlib.sha256(
                raw
            ).hexdigest()
            await receive_jira(
                settings=settings, store=store, queue=queue, body=body, delivery_id=delivery
            )
        return jsonify({"ok": True})

    return webhooks
