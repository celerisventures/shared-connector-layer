"""Where Slack and Teams call us. No product secret: each tool signs its own requests."""

from __future__ import annotations

import json

from flask import Blueprint, Response, jsonify, request

from connector_service.application.slack_events import receive, signed_by_slack
from connector_service.application.teams_events import receive_teams
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService


def chat_webhook_blueprint(
    settings: Settings, *, store: MetadataStoreService | None, queue: TaskQueueService | None
) -> Blueprint:
    webhooks = Blueprint("chat_webhooks", __name__, url_prefix="/v1/webhooks")

    @webhooks.post("/slack")
    async def slack():
        raw = request.get_data()
        if not signed_by_slack(
            settings.slack_signing_secret,
            request.headers.get("X-Slack-Request-Timestamp", ""),
            raw,
            request.headers.get("X-Slack-Signature", ""),
        ):
            raise ConnectorError("UNAUTHORIZED", "Bad signature")
        body = json.loads(raw)
        if body.get("type") == "url_verification":
            return jsonify({"challenge": body.get("challenge")})  # Slack wants it bare
        if store is None or queue is None:
            raise RuntimeError("No metadata store or task queue is set up")
        await receive(settings=settings, store=store, queue=queue, body=body)
        return jsonify({"ok": True})

    @webhooks.post("/teams")
    async def teams():
        # Graph subscription handshake: echo validationToken as plain text.
        validation = request.args.get("validationToken")
        if validation is not None:
            return Response(
                validation,
                status=200,
                content_type="text/plain",
                headers={"X-Content-Type-Options": "nosniff"},
            )
        raw = request.get_data()
        try:
            body = json.loads(raw)
        except ValueError:
            return Response(status=202)
        if store is None or queue is None:
            raise RuntimeError("No metadata store or task queue is set up")
        if isinstance(body, dict):
            await receive_teams(settings=settings, store=store, queue=queue, body=body)
        return Response(status=202)

    return webhooks
