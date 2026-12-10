from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class EmailDraft:
    to: list[str]
    subject: str
    text: str
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    html: str | None = None


@dataclass(frozen=True)
class ReplyDraft:
    text: str
    html: str | None = None
    reply_all: bool = False


@dataclass(frozen=True)
class EmailFilter:
    sender: str | None = None
    subject: str | None = None
    after: datetime | None = None
    before: datetime | None = None
    unread: bool | None = None


@dataclass(frozen=True)
class Attachment:
    name: str
    content_type: str
    size: int


@dataclass(frozen=True)
class EmailMessage:
    id: str
    thread_id: str
    sender: str
    to: list[str]
    subject: str
    received_at: datetime
    unread: bool
    text: str = ""
    html: str | None = None
    cc: list[str] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)


@dataclass(frozen=True)
class EmailPage:
    items: list[EmailMessage]
    next_page_token: str | None = None


@dataclass(frozen=True)
class SendResult:
    message_id: str
    thread_id: str
    sent_at: datetime


@dataclass(frozen=True)
class SyncPage:
    messages: list[EmailMessage]
    deleted_ids: list[str]
    next_page_token: str | None = None
    next_cursor: str | None = None
