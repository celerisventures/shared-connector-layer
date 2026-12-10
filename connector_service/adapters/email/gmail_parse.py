"""Turn a Gmail message resource into our EmailMessage type."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from email.utils import getaddresses

from connector_service.core.email import Attachment, EmailMessage


def _b64decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _header_map(payload: dict) -> dict[str, str]:
    return {
        item["name"].lower(): item["value"]
        for item in (payload.get("headers") or [])
        if isinstance(item, dict) and "name" in item and "value" in item
    }


def _addresses(value: str | None) -> list[str]:
    if not value:
        return []
    return [address for _, address in getaddresses([value]) if address]


def _walk_parts(part: dict, text: list[str], html: list[str], attachments: list[Attachment]) -> None:
    mime = (part.get("mimeType") or "").lower()
    filename = part.get("filename") or ""
    body = part.get("body") or {}
    data = body.get("data")
    size = int(body.get("size") or 0)

    if filename and (body.get("attachmentId") or data):
        attachments.append(
            Attachment(filename, mime or "application/octet-stream", size)
        )
    elif data and mime == "text/plain" and not filename:
        text.append(_b64decode(data).decode("utf-8", errors="replace"))
    elif data and mime == "text/html" and not filename:
        html.append(_b64decode(data).decode("utf-8", errors="replace"))

    for child in part.get("parts") or []:
        if isinstance(child, dict):
            _walk_parts(child, text, html, attachments)


def parse_gmail_message(resource: dict) -> EmailMessage:
    payload = resource.get("payload") or {}
    headers = _header_map(payload)
    text_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[Attachment] = []
    _walk_parts(payload, text_parts, html_parts, attachments)

    internal = resource.get("internalDate")
    if internal is not None:
        received_at = datetime.fromtimestamp(int(internal) / 1000, tz=timezone.utc)
    else:
        received_at = datetime.now(timezone.utc)

    labels = set(resource.get("labelIds") or [])
    return EmailMessage(
        id=resource["id"],
        thread_id=resource.get("threadId") or resource["id"],
        sender=headers.get("from") or "",
        to=_addresses(headers.get("to")),
        subject=headers.get("subject") or "",
        received_at=received_at,
        unread="UNREAD" in labels,
        text="\n".join(text_parts),
        html="\n".join(html_parts) if html_parts else None,
        cc=_addresses(headers.get("cc")),
        attachments=attachments,
    )


def gmail_search_query(filters) -> str:
    """Build a Gmail `q` string from EmailFilter."""
    parts: list[str] = []
    if filters.sender:
        parts.append(f"from:{filters.sender}")
    if filters.subject:
        parts.append(f"subject:{filters.subject}")
    if filters.after:
        parts.append("after:" + filters.after.astimezone(timezone.utc).strftime("%Y/%m/%d"))
    if filters.before:
        parts.append("before:" + filters.before.astimezone(timezone.utc).strftime("%Y/%m/%d"))
    if filters.unread is True:
        parts.append("is:unread")
    elif filters.unread is False:
        parts.append("-is:unread")
    return " ".join(parts)
