"""Google Calendar adapter (B12). Connector key: gcalendar."""

from __future__ import annotations

from datetime import date, datetime, timezone
from urllib.parse import quote

import httpx

from connector_service.adapters.google_http import call_google, json_body, raise_for_google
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

API = "https://www.googleapis.com/calendar/v3/"


def _cal(calendar_id: str) -> str:
    return quote(calendar_id, safe="")


def _parse_time(value: dict | None) -> tuple[datetime, bool]:
    if not value:
        raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Google")
    if value.get("date"):
        day = date.fromisoformat(value["date"])
        return datetime(day.year, day.month, day.day, tzinfo=timezone.utc), True
    raw = value.get("dateTime")
    if not raw:
        raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Google")
    when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when, False


def _time_body(when: datetime, all_day: bool) -> dict:
    if all_day:
        return {"date": when.date().isoformat()}
    return {"dateTime": when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}


def _event(body: dict, calendar_id: str) -> CalendarEvent:
    start, all_day = _parse_time(body.get("start"))
    end, _ = _parse_time(body.get("end"))
    updated_raw = body.get("updated") or body.get("created")
    if updated_raw:
        updated = datetime.fromisoformat(str(updated_raw).replace("Z", "+00:00"))
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
    else:
        updated = start
    attendees = [
        str(a.get("email"))
        for a in (body.get("attendees") or [])
        if isinstance(a, dict) and a.get("email")
    ]
    return CalendarEvent(
        id=str(body.get("id") or ""),
        calendar_id=calendar_id,
        title=str(body.get("summary") or ""),
        description=str(body.get("description") or ""),
        location=str(body.get("location") or ""),
        start_at=start,
        end_at=end,
        all_day=all_day,
        attendees=attendees,
        status=str(body.get("status") or "confirmed"),
        updated_at=updated,
    )


def _event_payload(draft: EventDraft) -> dict:
    if draft.start_at is None or draft.end_at is None:
        raise ConnectorError("INVALID_INPUT", "start_at and end_at are required")
    body: dict = {
        "summary": draft.title,
        "description": draft.description,
        "location": draft.location,
        "start": _time_body(draft.start_at, draft.all_day),
        "end": _time_body(draft.end_at, draft.all_day),
    }
    if draft.attendees:
        body["attendees"] = [{"email": email} for email in draft.attendees]
    return body


class GoogleCalendar(CalendarService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _call(
        self,
        method: str,
        path: str,
        *,
        token: str,
        params: dict | None = None,
        payload: dict | None = None,
        writes: bool = False,
    ) -> dict:
        response = await call_google(
            API,
            method,
            path,
            token=token,
            params=params,
            json_body=payload,
            writes=writes,
            transport=self._transport,
        )
        raise_for_google(response, writes=writes, not_found="Event not found")
        if response.status_code == 204:
            return {}
        return json_body(response)

    async def list_calendars(self, credential: OAuthCredential) -> list[CalendarRef]:
        body = await self._call("GET", "users/me/calendarList", token=credential.access_token)
        out: list[CalendarRef] = []
        for item in body.get("items") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            out.append(
                CalendarRef(
                    id=str(item["id"]),
                    name=str(item.get("summary") or item["id"]),
                    primary=bool(item.get("primary")),
                )
            )
        return out

    async def list_events(
        self,
        credential: OAuthCredential,
        filters: EventFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EventPage:
        calendar_id = filters.calendar_id or "primary"
        params: dict = {"maxResults": limit, "singleEvents": "true", "orderBy": "startTime"}
        if page_token:
            params["pageToken"] = page_token
        if filters.after:
            params["timeMin"] = filters.after.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        if filters.before:
            params["timeMax"] = filters.before.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        if filters.query:
            params["q"] = filters.query
        body = await self._call(
            "GET",
            f"calendars/{_cal(calendar_id)}/events",
            token=credential.access_token,
            params=params,
        )
        items = [
            _event(item, calendar_id)
            for item in (body.get("items") or [])
            if isinstance(item, dict) and item.get("id")
        ]
        return EventPage(items, body.get("nextPageToken"))

    async def get_event(
        self, credential: OAuthCredential, event_id: str, calendar_id: str | None = None
    ) -> CalendarEvent:
        cal = calendar_id or "primary"
        body = await self._call(
            "GET",
            f"calendars/{_cal(cal)}/events/{quote(event_id, safe='')}",
            token=credential.access_token,
        )
        return _event(body, cal)

    async def create_event(self, credential: OAuthCredential, draft: EventDraft) -> CalendarEvent:
        cal = draft.calendar_id or "primary"
        body = await self._call(
            "POST",
            f"calendars/{_cal(cal)}/events",
            token=credential.access_token,
            payload=_event_payload(draft),
            writes=True,
        )
        return _event(body, cal)

    async def update_event(
        self,
        credential: OAuthCredential,
        event_id: str,
        draft: EventDraft,
        calendar_id: str | None = None,
    ) -> CalendarEvent:
        cal = calendar_id or draft.calendar_id or "primary"
        body = await self._call(
            "PUT",
            f"calendars/{_cal(cal)}/events/{quote(event_id, safe='')}",
            token=credential.access_token,
            payload=_event_payload(draft),
            writes=True,
        )
        return _event(body, cal)

    async def cancel_event(
        self, credential: OAuthCredential, event_id: str, calendar_id: str | None = None
    ) -> None:
        cal = calendar_id or "primary"
        await self._call(
            "DELETE",
            f"calendars/{_cal(cal)}/events/{quote(event_id, safe='')}",
            token=credential.access_token,
            writes=True,
        )
