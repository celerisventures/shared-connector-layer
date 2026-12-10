"""Made-up mail. Nothing is sent anywhere."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from connector_service.adapters.pagination import page
from connector_service.core.credentials import Credential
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

_SEED = [
    EmailMessage(
        "FAKE-M1",
        "FAKE-T1",
        "asha@example.com",
        ["you@example.com"],
        "Welcome",
        datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc),
        True,
        text="Hello from fake mail",
    ),
    EmailMessage(
        "FAKE-M2",
        "FAKE-T2",
        "ravi@example.com",
        ["you@example.com"],
        "Report",
        datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc),
        False,
        text="Weekly numbers",
        cc=["ops@example.com"],
    ),
    EmailMessage(
        "FAKE-M3",
        "FAKE-T3",
        "meera@example.com",
        ["you@example.com"],
        "Unread ping",
        datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc),
        True,
        text="Please reply",
    ),
]
# Messages that appear only after a live sync cursor is established.
_NEW = [
    EmailMessage(
        "FAKE-M-NEW",
        "FAKE-T-NEW",
        "news@example.com",
        ["you@example.com"],
        "Just arrived",
        datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc),
        True,
        text="New since cursor",
    ),
]
_GOOD_CURSORS = frozenset({"FAKE-CUR-1"})


class FakeEmail(EmailService):
    def __init__(self) -> None:
        self._messages = list(_SEED)

    async def send(self, credential: Credential, draft: EmailDraft) -> SendResult:
        now = datetime.now(timezone.utc)
        message_id = f"FAKE-{uuid.uuid4().hex}"
        thread_id = f"FAKE-T-{uuid.uuid4().hex[:8]}"
        self._messages.append(
            EmailMessage(
                message_id,
                thread_id,
                "fake@example.com",
                list(draft.to),
                draft.subject,
                now,
                False,
                text=draft.text,
                html=draft.html,
                cc=list(draft.cc),
            )
        )
        return SendResult(message_id, thread_id, now)

    async def reply(
        self, credential: Credential, message_id: str, draft: ReplyDraft
    ) -> SendResult:
        original = await self.get_message(credential, message_id)
        now = datetime.now(timezone.utc)
        reply_id = f"FAKE-{uuid.uuid4().hex}"
        self._messages.append(
            EmailMessage(
                reply_id,
                original.thread_id,
                "fake@example.com",
                [original.sender],
                f"Re: {original.subject}",
                now,
                False,
                text=draft.text,
                html=draft.html,
            )
        )
        return SendResult(reply_id, original.thread_id, now)

    async def get_message(self, credential: Credential, message_id: str) -> EmailMessage:
        for message in self._messages:
            if message.id == message_id:
                return message
        raise ConnectorError("NOT_FOUND", "Message not found")

    async def list_messages(
        self,
        credential: Credential,
        filters: EmailFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EmailPage:
        found = [
            message
            for message in self._messages
            if (filters.sender is None or message.sender == filters.sender)
            and (filters.subject is None or filters.subject.lower() in message.subject.lower())
            and (filters.after is None or message.received_at >= filters.after)
            and (filters.before is None or message.received_at < filters.before)
            and (filters.unread is None or message.unread is filters.unread)
        ]
        items, next_token = page(found, page_token, limit)
        return EmailPage(items, next_token)

    async def list_new(
        self,
        credential: Credential,
        cursor: str | None = None,
        page_token: str | None = None,
    ) -> SyncPage:
        # cursor=None means "start from now": import no old mail.
        if cursor is None:
            return SyncPage([], [], None, "FAKE-CUR-1")
        if cursor not in _GOOD_CURSORS:
            raise ConnectorError("CURSOR_EXPIRED", "Mail sync cursor is no longer valid")
        items, next_token = page(_NEW, page_token, 50)
        next_cursor = "FAKE-CUR-1" if next_token is None else cursor
        return SyncPage(items, [], next_token, next_cursor)
