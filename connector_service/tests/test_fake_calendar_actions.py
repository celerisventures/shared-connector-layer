"""Calendar actions in fake mode for gcalendar (B11)."""

import base64
import hashlib

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.settings import load_settings

SECRET = "product-secret-for-tests"
HEADERS = {"Authorization": f"Bearer {SECRET}"}

WRITE_ACTIONS = {
    "calendar.createEvent",
    "calendar.updateEvent",
    "calendar.cancelEvent",
}


def make_client():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    return create_app(settings, store=store, secrets=secrets).test_client()


@pytest.fixture
def client():
    return make_client()


def connect(client):
    response = client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "gcalendar"})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def run(client, action, payload=None):
    connection_id = connect(client)["id"]
    headers = dict(HEADERS)
    if action in WRITE_ACTIONS:
        headers["Idempotency-Key"] = f"key-{action}"
    return client.post(
        f"/v1/connections/{connection_id}/actions/{action}", headers=headers, json=payload or {}
    )


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def assert_error(response, status, code):
    assert (response.status_code, response.get_json()["error"]["code"]) == (status, code)


def test_fake_calendar_connection(client):
    made = connect(client)
    assert made["connector"] == "gcalendar"
    assert made["status"] == "connected"


def test_list_calendars(client):
    listed = data(run(client, "calendar.listCalendars"))
    assert listed["calendars"][0]["id"] == "primary"
    assert listed["calendars"][0]["primary"] is True


def test_list_and_get_sample_event(client):
    page = data(run(client, "calendar.listEvents"))
    assert page["items"]
    event_id = page["items"][0]["id"]
    got = data(run(client, "calendar.getEvent", {"eventId": event_id}))
    assert got["id"] == event_id
    assert got["title"]


def test_create_event(client):
    created = data(
        run(
            client,
            "calendar.createEvent",
            {
                "title": "Demo",
                "startAt": "2030-01-01T10:00:00+00:00",
                "endAt": "2030-01-01T11:00:00+00:00",
                "attendees": ["asha@example.com"],
            },
        )
    )
    assert created["id"].startswith("FAKE-E-")
    assert created["title"] == "Demo"
    assert created["attendees"] == ["asha@example.com"]


def test_update_seeded_event(client):
    updated = data(
        run(
            client,
            "calendar.updateEvent",
            {
                "eventId": "FAKE-E1",
                "title": "Demo renamed",
                "startAt": "2030-01-01T10:00:00+00:00",
                "endAt": "2030-01-01T11:30:00+00:00",
            },
        )
    )
    assert updated["id"] == "FAKE-E1"
    assert updated["title"] == "Demo renamed"


def test_cancel_seeded_event(client):
    cancelled = data(run(client, "calendar.cancelEvent", {"eventId": "FAKE-E1"}))
    assert cancelled["cancelled"] is True


def test_missing_event_id_is_invalid(client):
    assert_error(run(client, "calendar.getEvent", {}), 400, "INVALID_INPUT")


def test_gcalendar_appears_in_catalog(client):
    listed = {
        entry["id"]: entry
        for entry in data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    }
    assert listed["gcalendar"]["type"] == "calendar"
    assert listed["gcalendar"]["auth"] == "fake"
    assert [a["name"] for a in listed["gcalendar"]["actions"]] == [
        "calendar.listCalendars",
        "calendar.listEvents",
        "calendar.getEvent",
        "calendar.createEvent",
        "calendar.updateEvent",
        "calendar.cancelEvent",
    ]
