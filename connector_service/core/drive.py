"""Shared Drive / file types (B13)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DriveFile:
    id: str
    name: str
    mime_type: str
    size: int | None
    parent_id: str | None
    modified_at: datetime | None
    web_url: str | None


@dataclass(frozen=True)
class DriveFilePage:
    items: list[DriveFile]
    next_page_token: str | None = None


@dataclass(frozen=True)
class DriveUpload:
    name: str
    mime_type: str
    content: bytes
    parent_id: str | None = None


@dataclass(frozen=True)
class DriveDownload:
    id: str
    name: str
    mime_type: str
    content: bytes
