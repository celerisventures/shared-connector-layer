"""Shared calendar types (B11)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class CalendarRef:
    id: str
    name: str
    primary: bool = False


@dataclass(frozen=True)
class CalendarEvent:
    id: str
    calendar_id: str
    title: str
    description: str
    location: str
    start_at: datetime
    end_at: datetime
    all_day: bool
    attendees: list[str]
    status: str
    updated_at: datetime


@dataclass(frozen=True)
class EventDraft:
    title: str
    description: str = ""
    location: str = ""
    start_at: datetime | None = None
    end_at: datetime | None = None
    all_day: bool = False
    attendees: list[str] = field(default_factory=list)
    calendar_id: str | None = None


@dataclass(frozen=True)
class EventPage:
    items: list[CalendarEvent]
    next_page_token: str | None = None


@dataclass(frozen=True)
class EventFilter:
    calendar_id: str | None = None
    after: datetime | None = None
    before: datetime | None = None
    query: str | None = None
