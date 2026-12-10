"""A Slack message becomes `message.received` for every product connected to that workspace."""

from __future__ import annotations

import hashlib
import hmac
import time

from connector_service.application.inbound import fan_out
from connector_service.config.settings import Settings
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService

TOLERANCE_SECONDS = 300
_PLAIN_SUBTYPES = (None, "file_share", "thread_broadcast")


def signed_by_slack(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    if not secret or not timestamp.isdigit():
        return False
    if abs(time.time() - int(timestamp)) > TOLERANCE_SECONDS:
        return False
    expected = "v0=" + hmac.new(secret.encode(), f"v0:{timestamp}:".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def _message(event: dict) -> dict | None:
    """None for anything a person did not just write."""
    if event.get("type") != "message" or event.get("bot_id") or event.get("subtype") not in _PLAIN_SUBTYPES:
        return None
    if not event.get("channel") or not event.get("ts"):
        return None
    return {
        "channelId": event["channel"],
        "userId": event.get("user"),
        "text": event.get("text", ""),
        "ts": event["ts"],
        "threadTs": event.get("thread_ts"),
    }


async def receive(
    *, settings: Settings, store: MetadataStoreService, queue: TaskQueueService, body: dict
) -> None:
    event, team = body.get("event"), body.get("team_id")
    if body.get("type") != "event_callback" or not isinstance(event, dict) or not isinstance(team, str):
        return
    message = _message(event)
    if message is None:
        return

    await fan_out(
        settings=settings, store=store, queue=queue, connector="slack", account_id=team,
        seen=str(body.get("event_id")), event_type="message.received",
        key=f"{message['channelId']}:{message['ts']}", data=message,
    )
