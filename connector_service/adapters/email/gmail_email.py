"""Gmail as an EmailService."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from connector_service.adapters.email.gmail_api import build_raw_message, call_gmail
from connector_service.adapters.email.gmail_parse import gmail_search_query, parse_gmail_message
from connector_service.core.credentials import OAuthCredential
from connector_service.core.email import (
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


def _headers(payload: dict) -> dict[str, str]:
    return {
        item["name"].lower(): item["value"]
        for item in (payload.get("headers") or [])
        if isinstance(item, dict) and "name" in item and "value" in item
    }


class GmailEmail(EmailService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _get_full(self, token: str, message_id: str) -> EmailMessage:
        resource = await call_gmail(
            f"users/me/messages/{message_id}",
            token=token,
            params={"format": "full"},
            transport=self._transport,
        )
        return parse_gmail_message(resource)

    async def send(self, credential: OAuthCredential, draft: EmailDraft) -> SendResult:
        raw = build_raw_message(
            to=draft.to,
            subject=draft.subject,
            text=draft.text,
            cc=draft.cc,
            bcc=draft.bcc,
            html=draft.html,
        )
        body = await call_gmail(
            "users/me/messages/send",
            token=credential.access_token,
            json_body={"raw": raw},
            writes=True,
            transport=self._transport,
        )
        return SendResult(
            body["id"],
            body.get("threadId") or body["id"],
            datetime.now(timezone.utc),
        )

    async def reply(
        self, credential: OAuthCredential, message_id: str, draft: ReplyDraft
    ) -> SendResult:
        original = await call_gmail(
            f"users/me/messages/{message_id}",
            token=credential.access_token,
            params={
                "format": "metadata",
                "metadataHeaders": ["Subject", "Message-ID", "References", "From", "To", "Cc"],
            },
            transport=self._transport,
        )
        headers = _headers(original.get("payload") or {})
        subject = headers.get("subject") or ""
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        sender = headers.get("from")
        if not sender:
            raise ConnectorError("PROVIDER_ERROR", "Gmail message has no sender")
        cc: list[str] = []
        if draft.reply_all:
            for name in ("to", "cc"):
                value = headers.get(name)
                if value:
                    cc.extend(part.strip() for part in value.split(",") if part.strip())

        message_id_header = headers.get("message-id")
        references = headers.get("references") or message_id_header or ""
        raw = build_raw_message(
            to=[sender],
            subject=subject,
            text=draft.text,
            cc=cc,
            html=draft.html,
            in_reply_to=message_id_header,
            references=references,
        )
        body = await call_gmail(
            "users/me/messages/send",
            token=credential.access_token,
            json_body={"raw": raw, "threadId": original.get("threadId")},
            writes=True,
            transport=self._transport,
        )
        return SendResult(
            body["id"],
            body.get("threadId") or original.get("threadId") or body["id"],
            datetime.now(timezone.utc),
        )

    async def get_message(self, credential: OAuthCredential, message_id: str) -> EmailMessage:
        return await self._get_full(credential.access_token, message_id)

    async def list_messages(
        self,
        credential: OAuthCredential,
        filters: EmailFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EmailPage:
        params: dict = {"maxResults": str(limit)}
        query = gmail_search_query(filters)
        if query:
            params["q"] = query
        if page_token:
            params["pageToken"] = page_token
        listing = await call_gmail(
            "users/me/messages",
            token=credential.access_token,
            params=params,
            transport=self._transport,
        )
        items: list[EmailMessage] = []
        for stub in listing.get("messages") or []:
            message_id = stub.get("id")
            if not message_id:
                continue
            items.append(await self._get_full(credential.access_token, message_id))
        return EmailPage(items, listing.get("nextPageToken") or None)

    async def list_new(
        self,
        credential: OAuthCredential,
        cursor: str | None = None,
        page_token: str | None = None,
    ) -> SyncPage:
        token = credential.access_token
        # cursor=None means "start from now": import no old mail.
        if cursor is None:
            profile = await call_gmail(
                "users/me/profile", token=token, transport=self._transport
            )
            history_id = profile.get("historyId")
            if not history_id:
                raise ConnectorError("PROVIDER_ERROR", "Gmail did not return a sync cursor")
            return SyncPage([], [], None, str(history_id))

        params: dict = {"startHistoryId": cursor}
        if page_token:
            params["pageToken"] = page_token
        try:
            history = await call_gmail(
                "users/me/history",
                token=token,
                params=params,
                transport=self._transport,
            )
        except ConnectorError as error:
            if error.code == "NOT_FOUND":
                raise ConnectorError(
                    "CURSOR_EXPIRED", "Mail sync cursor is no longer valid"
                ) from None
            raise

        added_ids: list[str] = []
        deleted_ids: list[str] = []
        seen_added: set[str] = set()
        seen_deleted: set[str] = set()
        for entry in history.get("history") or []:
            for item in entry.get("messagesAdded") or []:
                message = (item or {}).get("message") or {}
                message_id = message.get("id")
                if message_id and message_id not in seen_added:
                    seen_added.add(message_id)
                    added_ids.append(message_id)
            for item in entry.get("messagesDeleted") or []:
                message = (item or {}).get("message") or {}
                message_id = message.get("id")
                if message_id and message_id not in seen_deleted:
                    seen_deleted.add(message_id)
                    deleted_ids.append(message_id)

        messages: list[EmailMessage] = []
        for message_id in added_ids:
            try:
                messages.append(await self._get_full(token, message_id))
            except ConnectorError as error:
                if error.code == "NOT_FOUND":
                    continue  # deleted again before we fetched it
                raise

        next_cursor = history.get("historyId")
        return SyncPage(
            messages,
            deleted_ids,
            history.get("nextPageToken") or None,
            str(next_cursor) if next_cursor is not None else cursor,
        )
