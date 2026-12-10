"""Where HubSpot and Salesforce call us. No product secret: each tool signs its own requests."""

from __future__ import annotations

import json

from flask import Blueprint, jsonify, request

from connector_service.application.crm_webhooks import (
    receive_hubspot,
    receive_salesforce,
    salesforce_secret,
    signed_by_hubspot,
)
from connector_service.application.events import SIGNATURE_HEADER, verify_signature
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService


def crm_webhook_blueprint(
    settings: Settings, *, store: MetadataStoreService | None, queue: TaskQueueService | None
) -> Blueprint:
    webhooks = Blueprint("crm_webhooks", __name__, url_prefix="/v1/webhooks")

    def services() -> dict:
        if store is None or queue is None:
            raise RuntimeError("No metadata store or task queue is set up")
        return {"settings": settings, "store": store, "queue": queue}

    @webhooks.post("/hubspot")
    async def hubspot():
        raw = request.get_data()
        if not signed_by_hubspot(
            settings.hubspot_client_secret,
            f"{settings.public_base_url}/v1/webhooks/hubspot",  # what HubSpot was told to call
            request.headers.get("X-HubSpot-Request-Timestamp", ""),
            raw,
            request.headers.get("X-HubSpot-Signature-v3", ""),
        ):
            raise ConnectorError("UNAUTHORIZED", "Bad signature")
        items = json.loads(raw)
        await receive_hubspot(items=items if isinstance(items, list) else [], **services())
        return jsonify({"ok": True})

    @webhooks.post("/salesforce")
    async def salesforce():
        raw = request.get_data()
        try:
            body = json.loads(raw)
            org_id, records = str(body["orgId"]), list(body["records"])
        except (ValueError, KeyError, TypeError):
            raise ConnectorError("UNAUTHORIZED", "Bad signature") from None
        master = settings.salesforce_webhook_secret
        if not master or not verify_signature(
            salesforce_secret(master, org_id), raw, request.headers.get(SIGNATURE_HEADER, "")
        ):
            raise ConnectorError("UNAUTHORIZED", "Bad signature")
        await receive_salesforce(org_id=org_id, records=records, **services())
        return jsonify({"ok": True})

    return webhooks
