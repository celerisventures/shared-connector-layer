from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SentMessage:
    message_id: str
    to: str
    sent_at: datetime


@dataclass(frozen=True)
class MediaFile:
    mime_type: str
    filename: str
    content: bytes


@dataclass(frozen=True)
class MediaPointer:
    """Where a live file lives on the homeserver. Not the file, and not a message."""

    id: str
    connection_id: str
    mxc: str
    mime_type: str
    filename: str
    expires_at: datetime
