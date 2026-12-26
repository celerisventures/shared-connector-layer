"""Calendar actions for gcalendar (B11)."""

from __future__ import annotations

from connector_service.application import fields as f
from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.core.calendar import EventDraft, EventFilter
from connector_service.core.errors import ConnectorError
from connector_service.ports.calendar_service import CalendarService

CONNECTORS = ("gcalendar",)


def _draft(payload: dict) -> EventDraft:
    start = read.optional_time(payload, "startAt")
    end = read.optional_time(payload, "endAt")
    if start is None or end is None:
        raise ConnectorError("INVALID_INPUT", "startAt and endAt are required")
    attendees = payload.get("attendees")
    if attendees is None:
        people: list[str] = []
    else:
        people = read.addresses(payload, "attendees")
    return EventDraft(
        title=read.text(payload, "title"),
        description=read.optional_text(payload, "description") or "",
        location=read.optional_text(payload, "location") or "",
        start_at=start,
        end_at=end,
        all_day=read.flag(payload, "allDay"),
        attendees=people,
        calendar_id=read.optional_text(payload, "calendarId"),
    )


_EVENT_FIELDS = [
    f.text("title", required=True),
    f.datetime_("startAt", required=True),
    f.datetime_("endAt", required=True),
    f.longtext("description"),
    f.text("location"),
    f.boolean("allDay"),
    f.listing("attendees", of="text", note="Email addresses to invite"),
    f.text("calendarId", note="Leave empty for the default calendar"),
]


async def list_calendars(calendar: CalendarService, credential, payload: dict):
    return {"calendars": await calendar.list_calendars(credential)}


async def list_events(calendar: CalendarService, credential, payload: dict):
    return await calendar.list_events(
        credential,
        EventFilter(
            calendar_id=read.optional_text(payload, "calendarId"),
            after=read.optional_time(payload, "after"),
            before=read.optional_time(payload, "before"),
            query=read.optional_text(payload, "query"),
        ),
        read.optional_text(payload, "pageToken"),
        read.limit(payload, 50),
    )


async def get_event(calendar: CalendarService, credential, payload: dict):
    return await calendar.get_event(
        credential,
        read.text(payload, "eventId"),
        read.optional_text(payload, "calendarId"),
    )


async def create_event(calendar: CalendarService, credential, payload: dict):
    return await calendar.create_event(credential, _draft(payload))


async def update_event(calendar: CalendarService, credential, payload: dict):
    return await calendar.update_event(
        credential,
        read.text(payload, "eventId"),
        _draft(payload),
        read.optional_text(payload, "calendarId"),
    )


async def cancel_event(calendar: CalendarService, credential, payload: dict):
    await calendar.cancel_event(
        credential,
        read.text(payload, "eventId"),
        read.optional_text(payload, "calendarId"),
    )
    return {"cancelled": True}


for _connector in CONNECTORS:
    register_action(
        _connector, "calendar.listCalendars", list_calendars, writes=False,
        returns="CalendarRef", returns_many=True, fields=[],
    )
    register_action(
        _connector, "calendar.listEvents", list_events, writes=False,
        returns="EventPage",
        fields=[
            f.text("calendarId", note="Leave empty for the default calendar"),
            f.datetime_("after"),
            f.datetime_("before"),
            f.text("query", note="Match words in the title"),
            f.page_token(),
            f.limit(),
        ],
    )
    register_action(
        _connector, "calendar.getEvent", get_event, writes=False,
        returns="CalendarEvent",
        fields=[f.text("eventId", required=True), f.text("calendarId")],
    )
    register_action(
        _connector, "calendar.createEvent", create_event, writes=True,
        returns="CalendarEvent", fields=_EVENT_FIELDS,
    )
    register_action(
        _connector, "calendar.updateEvent", update_event, writes=True,
        returns="CalendarEvent",
        fields=[f.text("eventId", required=True), *_EVENT_FIELDS],
    )
    register_action(
        _connector, "calendar.cancelEvent", cancel_event, writes=True,
        returns="object",
        fields=[f.text("eventId", required=True), f.text("calendarId")],
    )
