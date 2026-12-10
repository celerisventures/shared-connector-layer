"""Telling a product something happened: queue the event, sign it, deliver it."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import date, datetime, timezone

import httpx

from connector_service.config.settings import Settings
from connector_service.core.connections import Connection
from connector_service.core.jobs import Job
from connector_service.ports.task_queue_service import TaskQueueService

DELIVER_JOB = "event.deliver"
SIGNATURE_HEADER = "Connector-Signature"
SIGNATURE_TOLERANCE_SECONDS = 300
MAX_ATTEMPTS = 12  # about 19 minutes with the scheduler's back-off
TIMEOUT_SECONDS = 10


def _hmac(secret: str, timestamp: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def sign(secret: str, body: bytes, now: float | None = None) -> str:
    timestamp = int(now if now is not None else datetime.now(timezone.utc).timestamp())
    return f"t={timestamp},v1={_hmac(secret, timestamp, body)}"


def verify_signature(secret: str, body: bytes, header: str, now: float | None = None) -> bool:
    """What a receiver does. Also the reference for products not written in Python."""
    match = re.fullmatch(r"t=(\d+),v1=([0-9a-f]{64})", header or "")
    if not match:
        return False
    timestamp = int(match[1])
    current = now if now is not None else datetime.now(timezone.utc).timestamp()
    if abs(current - timestamp) > SIGNATURE_TOLERANCE_SECONDS:
        return False
    return hmac.compare_digest(match[2], _hmac(secret, timestamp, body))


def _plain(data: dict) -> dict:
    """As the API replies show things: dates in ISO form, amounts as text."""
    return json.loads(json.dumps(data, default=lambda v: v.isoformat() if isinstance(v, date) else str(v)))


async def publish_event(
    *,
    queue: TaskQueueService,
    settings: Settings,
    connection: Connection,
    event_type: str,
    key: str,
    data: dict,
) -> str | None:
    """Queues one event and returns its id, or None if the product takes no events.

    `key` names the happening (for example the vendor's message id), so the same one
    always gets the same event id.
    """
    product = connection.scope.product_id
    if settings.webhook_for(product) is None:
        return None
    event_id = hashlib.sha256(f"{connection.id}\n{event_type}\n{key}".encode()).hexdigest()[:32]
    event = {
        "id": event_id,
        "type": event_type,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "connectionId": connection.id,
        "connector": connection.connector,
        "reference": connection.reference,
        "data": _plain(data),
    }
    await queue.enqueue(DELIVER_JOB, {"product_id": product, "event": event}, dedupe_key=event_id)
    return event_id


def delivery_handler(settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
    """Raises for anything but a 2xx, so the scheduler retries."""

    async def deliver(job: Job) -> None:
        webhook = settings.webhook_for(job.payload["product_id"])
        if webhook is None:
            raise RuntimeError("No webhook is set up for this product")
        body = json.dumps(job.payload["event"], separators=(",", ":"), ensure_ascii=False).encode()
        headers = {"Content-Type": "application/json", SIGNATURE_HEADER: sign(webhook.secret, body)}
        # No redirects: the event goes only to the configured address.
        async with httpx.AsyncClient(
            transport=transport, timeout=TIMEOUT_SECONDS, follow_redirects=False
        ) as client:
            response = await client.post(webhook.url, content=body, headers=headers)
        if not response.is_success:
            raise RuntimeError(f"The product answered {response.status_code}")

    return deliver
