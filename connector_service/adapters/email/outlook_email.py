"""Outlook / Microsoft Graph as an EmailService (B5/B6). Inbox for list_new."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from connector_service.adapters.email.outlook_api import (
    call_graph,
    refuse_header_injection,
    recipient,
)
from connector_service.core.credentials import OAuthCredential
from connector_service.core.email import (
    Attachment,
    EmailDraft,
    EmailFilter,
    EmailMessage,
    EmailPage,
    ReplyDraft,
    SendResult,
    SyncPage,
)
from connector_service.core.errors import ConnectorError
from connector_service.ports.email_service import EmailService

SELECT = (
    "id,conversationId,subject,body,bodyPreview,from,toRecipients,ccRecipients,"
    "receivedDateTime,isRead,hasAttachments"
)
EXPAND_ATTACHMENTS = "attachments($select=name,contentType,size,isInline)"

# Encoded into the first deltaLink; Graph then returns creates only (not read/flag updates).
# $expand is included so mail.received from list_new gets attachment metadata too.
_DELTA_CREATED = {
    "$select": SELECT,
    "$expand": EXPAND_ATTACHMENTS,
    "changeType": "created",
}


def _parse_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _addresses(items: list | None) -> list[str]:
    out: list[str] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        address = (item.get("emailAddress") or {}).get("address")
        if address:
            out.append(str(address))
    return out


def _parse_attachments(body: dict) -> list[Attachment]:
    out: list[Attachment] = []
    for item in body.get("attachments") or []:
        if not isinstance(item, dict) or item.get("isInline"):
            continue
        out.append(
            Attachment(
                str(item.get("name") or "attachment"),
                str(item.get("contentType") or "application/octet-stream"),
                int(item.get("size") or 0),
            )
        )
    return out


def _parse_message(body: dict) -> EmailMessage:
    sender = ((body.get("from") or {}).get("emailAddress") or {}).get("address") or ""
    content = body.get("body") or {}
    content_type = str(content.get("contentType") or "").lower()
    text = ""
    html = None
    raw = str(content.get("content") or "")
    if content_type == "html":
        html = raw
        text = str(body.get("bodyPreview") or "")
    else:
        text = raw or str(body.get("bodyPreview") or "")
    return EmailMessage(
        id=str(body.get("id") or ""),
        thread_id=str(body.get("conversationId") or body.get("id") or ""),
        sender=str(sender),
        to=_addresses(body.get("toRecipients")),
        subject=str(body.get("subject") or ""),
        received_at=_parse_time(body.get("receivedDateTime")),
        unread=not bool(body.get("isRead")),
        text=text,
        html=html,
        cc=_addresses(body.get("ccRecipients")),
        attachments=_parse_attachments(body),
    )


def _message_payload(draft: EmailDraft) -> dict:
    refuse_header_injection(draft.subject, *draft.to, *draft.cc, *draft.bcc)
    body: dict = {
        "subject": draft.subject,
        "body": {
            "contentType": "HTML" if draft.html else "Text",
            "content": draft.html if draft.html else draft.text,
        },
        "toRecipients": [recipient(address) for address in draft.to],
    }
    if draft.cc:
        body["ccRecipients"] = [recipient(address) for address in draft.cc]
    if draft.bcc:
        body["bccRecipients"] = [recipient(address) for address in draft.bcc]
    return body


class OutlookEmail(EmailService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _call(
        self,
        method: str,
        path: str,
        *,
        token: str,
        params: dict | None = None,
        json_body: dict | None = None,
        writes: bool = False,
        absolute_url: str | None = None,
    ) -> dict | None:
        return await call_graph(
            method,
            path,
            token=token,
            params=params,
            json_body=json_body,
            writes=writes,
            absolute_url=absolute_url,
            transport=self._transport,
        )

    async def send(self, credential: OAuthCredential, draft: EmailDraft) -> SendResult:
        # Draft then send so Graph returns a stable id (immutable Prefer header).
        created = await self._call(
            "POST",
            "me/messages",
            token=credential.access_token,
            json_body=_message_payload(draft),
            writes=True,
        )
        if not created or not created.get("id"):
            raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return a draft id")
        message_id = str(created["id"])
        await self._call(
            "POST",
            f"me/messages/{message_id}/send",
            token=credential.access_token,
            writes=True,
        )
        return SendResult(
            message_id,
            str(created.get("conversationId") or message_id),
            datetime.now(timezone.utc),
        )

    async def reply(
        self, credential: OAuthCredential, message_id: str, draft: ReplyDraft
    ) -> SendResult:
        path = (
            f"me/messages/{message_id}/createReplyAll"
            if draft.reply_all
            else f"me/messages/{message_id}/createReply"
        )
        created = await self._call("POST", path, token=credential.access_token, writes=True)
        if not created or not created.get("id"):
            raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return a reply draft")
        reply_id = str(created["id"])
        patch = {
            "body": {
                "contentType": "HTML" if draft.html else "Text",
                "content": draft.html if draft.html else draft.text,
            }
        }
        await self._call(
            "PATCH",
            f"me/messages/{reply_id}",
            token=credential.access_token,
            json_body=patch,
            writes=True,
        )
        await self._call(
            "POST",
            f"me/messages/{reply_id}/send",
            token=credential.access_token,
            writes=True,
        )
        return SendResult(
            reply_id,
            str(created.get("conversationId") or reply_id),
            datetime.now(timezone.utc),
        )

    async def get_message(self, credential: OAuthCredential, message_id: str) -> EmailMessage:
        body = await self._call(
            "GET",
            f"me/messages/{message_id}",
            token=credential.access_token,
            params={"$select": SELECT, "$expand": EXPAND_ATTACHMENTS},
        )
        if not body:
            raise ConnectorError("NOT_FOUND", "Message not found")
        return _parse_message(body)

    async def list_messages(
        self,
        credential: OAuthCredential,
        filters: EmailFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EmailPage:
        # Inbox only (B6).
        if page_token:
            body = await self._call(
                "GET", "", token=credential.access_token, absolute_url=page_token
            )
        else:
            # Graph rejects mixing from/isRead $filter with $orderby receivedDateTime.
            # Keep server order only for date-only (or empty) filters; otherwise filter
            # sender/unread client-side after a date-ordered (or unfiltered) fetch.
            date_clauses: list[str] = []
            if filters.after:
                date_clauses.append(
                    f"receivedDateTime ge {filters.after.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"
                )
            if filters.before:
                date_clauses.append(
                    f"receivedDateTime lt {filters.before.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"
                )
            params: dict = {
                "$top": str(limit),
                "$select": SELECT,
                "$orderby": "receivedDateTime desc",
                "$expand": EXPAND_ATTACHMENTS,
            }
            if date_clauses:
                params["$filter"] = " and ".join(date_clauses)
            body = await self._call(
                "GET",
                "me/mailFolders/inbox/messages",
                token=credential.access_token,
                params=params,
            )
        if not body:
            return EmailPage([], None)
        items = [_parse_message(item) for item in (body.get("value") or []) if isinstance(item, dict)]
        if filters.sender:
            needle = filters.sender.lower()
            items = [item for item in items if item.sender.lower() == needle]
        if filters.unread is True:
            items = [item for item in items if item.unread]
        elif filters.unread is False:
            items = [item for item in items if not item.unread]
        if filters.subject:
            needle = filters.subject.lower()
            items = [item for item in items if needle in item.subject.lower()]
        return EmailPage(items, body.get("@odata.nextLink"))

    async def list_new(
        self,
        credential: OAuthCredential,
        cursor: str | None = None,
        page_token: str | None = None,
    ) -> SyncPage:
        token = credential.access_token
        # cursor=None: establish a delta link with changeType=created; import no old mail.
        # changeType must be on this first request so Graph encodes it into deltaLink.
        if cursor is None:
            body = await self._call(
                "GET",
                "me/mailFolders/inbox/messages/delta",
                token=token,
                params=dict(_DELTA_CREATED),
            )
            # Drain pages until deltaLink; ignore historical messages.
            while body and body.get("@odata.nextLink") and not body.get("@odata.deltaLink"):
                body = await self._call(
                    "GET", "", token=token, absolute_url=body["@odata.nextLink"]
                )
            delta = (body or {}).get("@odata.deltaLink")
            if not delta:
                raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return a sync cursor")
            return SyncPage([], [], None, str(delta))

        url = page_token or cursor
        try:
            body = await self._call("GET", "", token=token, absolute_url=url)
        except ConnectorError as error:
            if error.code == "CURSOR_EXPIRED":
                raise
            if error.code == "NOT_FOUND":
                raise ConnectorError(
                    "CURSOR_EXPIRED", "Mail sync cursor is no longer valid"
                ) from None
            raise
        if not body:
            return SyncPage([], [], None, cursor)

        # changeType=created can still leak read/unread rows; those often lack receivedDateTime.
        messages: list[EmailMessage] = []
        deleted_ids: list[str] = []
        for item in body.get("value") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            if item.get("@removed"):
                deleted_ids.append(str(item["id"]))
                continue
            if not item.get("receivedDateTime"):
                continue
            messages.append(_parse_message(item))

        next_page = body.get("@odata.nextLink")
        next_cursor = body.get("@odata.deltaLink") or cursor
        return SyncPage(messages, deleted_ids, next_page, str(next_cursor) if next_cursor else cursor)
