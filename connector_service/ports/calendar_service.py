from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.calendar import (
    CalendarEvent,
    CalendarRef,
    EventDraft,
    EventFilter,
    EventPage,
)
from connector_service.core.credentials import OAuthCredential


class CalendarService(ABC):
    """Calendar provider (Google Calendar, later Outlook)."""

    @abstractmethod
    async def list_calendars(self, credential: OAuthCredential) -> list[CalendarRef]: ...

    @abstractmethod
    async def list_events(
        self,
        credential: OAuthCredential,
        filters: EventFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EventPage: ...

    @abstractmethod
    async def get_event(
        self, credential: OAuthCredential, event_id: str, calendar_id: str | None = None
    ) -> CalendarEvent: ...

    @abstractmethod
    async def create_event(self, credential: OAuthCredential, draft: EventDraft) -> CalendarEvent: ...

    @abstractmethod
    async def update_event(
        self,
        credential: OAuthCredential,
        event_id: str,
        draft: EventDraft,
        calendar_id: str | None = None,
    ) -> CalendarEvent: ...

    @abstractmethod
    async def cancel_event(
        self, credential: OAuthCredential, event_id: str, calendar_id: str | None = None
    ) -> None: ...
