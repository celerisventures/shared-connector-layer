"""Real Google Calendar adapter against made-up Google HTTP responses (B12)."""

import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from connector_service.adapters.calendar.google_calendar import GoogleCalendar
from connector_service.core.calendar import EventDraft, EventFilter
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
TOKEN = OAuthCredential("ya29-test")


def calendar(replies):
    requests = []
    queue = list(replies)

    def handle(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        if body is None:
            return httpx.Response(status)
        return httpx.Response(status, json=body)

    return GoogleCalendar(transport=httpx.MockTransport(handle)), requests


def test_list_calendars():
    adapter, requests = calendar(
        [
            (
                200,
                {
                    "items": [
                        {"id": "primary", "summary": "Primary", "primary": True},
                        {"id": "work", "summary": "Work"},
                    ]
                },
            )
        ]
    )
    result = run(adapter.list_calendars(TOKEN))
    assert result[0].id == "primary"
    assert result[0].primary is True
    assert result[1].name == "Work"
    assert requests[0].headers["Authorization"] == "Bearer ya29-test"


def test_create_event_posts_times_and_returns_core_type():
    adapter, requests = calendar(
        [
            (
                200,
                {
                    "id": "e1",
                    "summary": "Demo",
                    "description": "",
                    "location": "",
                    "status": "confirmed",
                    "updated": "2030-01-01T09:00:00Z",
                    "start": {"dateTime": "2030-01-01T10:00:00Z"},
                    "end": {"dateTime": "2030-01-01T11:00:00Z"},
                    "attendees": [{"email": "asha@example.com"}],
                },
            )
        ]
    )
    event = run(
        adapter.create_event(
            TOKEN,
            EventDraft(
                title="Demo",
                start_at=datetime(2030, 1, 1, 10, tzinfo=timezone.utc),
                end_at=datetime(2030, 1, 1, 11, tzinfo=timezone.utc),
                attendees=["asha@example.com"],
            ),
        )
    )
    assert event.id == "e1"
    assert event.title == "Demo"
    assert event.attendees == ["asha@example.com"]
    assert "calendars/primary/events" in str(requests[0].url)


def test_cancel_event_delete_not_found():
    adapter, _ = calendar([(404, {"error": {"message": "Not Found"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.cancel_event(TOKEN, "missing"))
    assert caught.value.code == "NOT_FOUND"


def test_revoked_token_needs_reconnect():
    adapter, _ = calendar([(401, {"error": {"message": "Invalid Credentials"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.list_events(TOKEN, EventFilter()))
    assert caught.value.code == "NEEDS_RECONNECT"


def test_list_events_maps_all_day():
    adapter, _ = calendar(
        [
            (
                200,
                {
                    "items": [
                        {
                            "id": "all-day",
                            "summary": "Holiday",
                            "status": "confirmed",
                            "updated": "2030-01-01T00:00:00Z",
                            "start": {"date": "2030-01-02"},
                            "end": {"date": "2030-01-03"},
                        }
                    ]
                },
            )
        ]
    )
    page = run(adapter.list_events(TOKEN, EventFilter()))
    assert page.items[0].all_day is True
    assert page.items[0].start_at.date().isoformat() == "2030-01-02"
