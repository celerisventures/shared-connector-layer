from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SentMessage:
    message_id: str
    channel_id: str
    sent_at: datetime


@dataclass(frozen=True)
class Channel:
    id: str
    name: str


@dataclass(frozen=True)
class ChannelPage:
    channels: list[Channel]
    next_page_token: str | None = None


@dataclass(frozen=True)
class ChatUser:
    id: str
    name: str
    email: str


@dataclass(frozen=True)
class Subscription:
    id: str
    expires_at: datetime


@dataclass(frozen=True)
class ChatMessage:
    id: str
    user_id: str
    user_name: str
    text: str
    sent_at: datetime
    reply_to_id: str | None
    from_app: bool
    kind: str


@dataclass(frozen=True)
class Watcher:
    product_id: str
    connection_id: str
    user_id: str


@dataclass(frozen=True)
class ChannelWatch:
    tenant_id: str
    target: str
    subscription_id: str
    expires_at: datetime
    owner_connection_id: str
    watchers: tuple[Watcher, ...]

