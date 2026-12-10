"""In-memory calendar for fake mode (B11)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from connector_service.core.calendar import (
    CalendarEvent,
    CalendarRef,
    EventDraft,
    EventFilter,
    EventPage,
)
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.calendar_service import CalendarService

PRIMARY = CalendarRef("primary", "Primary", primary=True)


class FakeCalendar(CalendarService):
    def __init__(self) -> None:
        self._events: dict[str, CalendarEvent] = {}
        now = datetime.now(timezone.utc)
        sample = CalendarEvent(
            id="FAKE-E1",
            calendar_id="primary",
            title="Fake standup",
            description="Made-up event",
            location="",
            start_at=now + timedelta(hours=1),
            end_at=now + timedelta(hours=2),
            all_day=False,
            attendees=["asha@example.com"],
            status="confirmed",
            updated_at=now,
        )
        self._events[sample.id] = sample

    async def list_calendars(self, credential: OAuthCredential) -> list[CalendarRef]:
        return [PRIMARY, CalendarRef("work", "Work", primary=False)]

    async def list_events(
        self,
        credential: OAuthCredential,
        filters: EventFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EventPage:
        calendar_id = filters.calendar_id or "primary"
        items = [
            e
            for e in self._events.values()
            if e.calendar_id == calendar_id
            and (filters.after is None or e.start_at >= filters.after)
            and (filters.before is None or e.start_at < filters.before)
            and (filters.query is None or filters.query.lower() in e.title.lower())
            and e.status != "cancelled"
        ]
        items.sort(key=lambda e: e.start_at)
        return EventPage(items[:limit], None)

    async def get_event(
        self, credential: OAuthCredential, event_id: str, calendar_id: str | None = None
    ) -> CalendarEvent:
        event = self._events.get(event_id)
        if event is None or event.status == "cancelled":
            raise ConnectorError("NOT_FOUND", "Event not found")
        return event

    async def create_event(self, credential: OAuthCredential, draft: EventDraft) -> CalendarEvent:
        if draft.start_at is None or draft.end_at is None:
            raise ConnectorError("INVALID_INPUT", "start_at and end_at are required")
        now = datetime.now(timezone.utc)
        event = CalendarEvent(
            id=f"FAKE-E-{uuid4().hex[:8]}",
            calendar_id=draft.calendar_id or "primary",
            title=draft.title,
            description=draft.description,
            location=draft.location,
            start_at=draft.start_at,
            end_at=draft.end_at,
            all_day=draft.all_day,
            attendees=list(draft.attendees),
            status="confirmed",
            updated_at=now,
        )
        self._events[event.id] = event
        return event

    async def update_event(
        self,
        credential: OAuthCredential,
        event_id: str,
        draft: EventDraft,
        calendar_id: str | None = None,
    ) -> CalendarEvent:
        current = await self.get_event(credential, event_id, calendar_id)
        if draft.start_at is None or draft.end_at is None:
            raise ConnectorError("INVALID_INPUT", "start_at and end_at are required")
        updated = CalendarEvent(
            id=current.id,
            calendar_id=draft.calendar_id or current.calendar_id,
            title=draft.title,
            description=draft.description,
            location=draft.location,
            start_at=draft.start_at,
            end_at=draft.end_at,
            all_day=draft.all_day,
            attendees=list(draft.attendees),
            status="confirmed",
            updated_at=datetime.now(timezone.utc),
        )
        self._events[event_id] = updated
        return updated

    async def cancel_event(
        self, credential: OAuthCredential, event_id: str, calendar_id: str | None = None
    ) -> None:
        current = await self.get_event(credential, event_id, calendar_id)
        self._events[event_id] = CalendarEvent(
            id=current.id,
            calendar_id=current.calendar_id,
            title=current.title,
            description=current.description,
            location=current.location,
            start_at=current.start_at,
            end_at=current.end_at,
            all_day=current.all_day,
            attendees=list(current.attendees),
            status="cancelled",
            updated_at=datetime.now(timezone.utc),
        )
