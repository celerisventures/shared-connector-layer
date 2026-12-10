"""HubSpot and Salesforce telling us a record changed."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

from connector_service.application.inbound import fan_out

TOLERANCE_SECONDS = 300
_ACTIONS = {"creation": "created", "propertyChange": "updated", "deletion": "deleted"}
_OBJECT_TYPES = {"0-1": "contact", "0-3": "deal"}


def signed_by_hubspot(secret: str, url: str, timestamp: str, body: bytes, signature: str) -> bool:
    """HubSpot's v3 signature: the app's client secret over method, address, body and time."""
    if not secret or not timestamp.isdigit():
        return False
    if abs(time.time() - int(timestamp) / 1000) > TOLERANCE_SECONDS:
        return False
    message = b"POST" + url.encode() + body + timestamp.encode()
    expected = base64.b64encode(hmac.new(secret.encode(), message, hashlib.sha256).digest())
    return hmac.compare_digest(expected, signature.encode())


def salesforce_secret(master: str, org_id: str) -> str:
    """Each org gets its own, so one customer cannot sign events for another."""
    return hmac.new(master.encode(), org_id.encode(), hashlib.sha256).hexdigest()


async def receive_hubspot(*, items: list, **services) -> None:
    for item in items:
        if not isinstance(item, dict):
            continue
        kind, _, action = str(item.get("subscriptionType", "")).partition(".")
        if kind == "object":  # the newer subscription style names the type by id
            kind = _OBJECT_TYPES.get(item.get("objectTypeId"), "")
        if kind not in ("contact", "deal", "company") or action not in _ACTIONS:
            continue
        record = str(item.get("objectId"))
        key = f"{record}:{action}:{item.get('occurredAt')}:{item.get('propertyName')}"
        data = {"id": record}
        if item.get("propertyName"):
            data.update(property=item["propertyName"], value=item.get("propertyValue"))
        await fan_out(
            connector="hubspot", account_id=str(item.get("portalId")), seen=key,
            event_type=f"{kind}.{_ACTIONS[action]}", key=key, data=data, **services,
        )


async def receive_salesforce(*, org_id: str, records: list, **services) -> None:
    for record in records:
        if not isinstance(record, dict):
            continue
        kind, action, fields = record.get("type"), record.get("action"), record.get("fields")
        if kind not in ("contact", "deal") or action not in ("created", "updated", "deleted"):
            continue
        key = f"{record.get('id')}:{action}:{record.get('updatedAt')}"
        await fan_out(
            connector="salesforce", account_id=org_id, seen=key, event_type=f"{kind}.{action}",
            key=key, data={**(fields if isinstance(fields, dict) else {}), "id": record.get("id")},
            **services,
        )
