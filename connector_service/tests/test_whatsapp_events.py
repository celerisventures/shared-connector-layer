"""Live WhatsApp events from Matrix state. No homeserver is contacted."""

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone

import httpx

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.adapters.whatsapp.matrix_sync import sync_enabled
from connector_service.adapters.whatsapp.mautrix_messaging import MautrixMessaging
from connector_service.application.whatsapp_actions import send_message as send_action
from connector_service.application.whatsapp_events import ingest_room
from connector_service.application.whatsapp_portals import clear_portals, remember_portal
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.messaging import MediaPointer
from connector_service.tests.test_fake_actions import assert_error, data
from connector_service.tests.test_whatsapp_pairing import headers, make_client

SENDER = "@whatsapp_919811111111:connector.local"
LID = "@whatsapp_lid-ABC:connector.local"
ROOM = "!room:connector.local"


def settings(**extra):
    acme = hashlib.sha256(b"acme-secret").hexdigest()
    other = hashlib.sha256(b"other-secret").hexdigest()
    values = {
        "APP_ENV": "test",
        "PRODUCTS": f"acme:{acme},other:{other}",
        "USE_FAKE_ADAPTERS": "false",
        "MATRIX_HOMESERVER_URL": "http://synapse:8008",
        "MATRIX_SERVER_NAME": "connector.local",
        "MATRIX_BOT_ACCESS_TOKEN": "bot-token-for-tests",
        "WEBHOOK_URL_ACME": "http://acme.test/events",
        "WEBHOOK_SECRET_ACME": "a" * 32,
        "WEBHOOK_URL_OTHER": "http://other.test/events",
        "WEBHOOK_SECRET_OTHER": "b" * 32,
    }
    values.update(extra)
    return load_settings(values)


def world():
    return settings(), MemoryMetadataStore(), MemoryTaskQueue()


def member(user_id: str, name: str = "Ada") -> dict:
    return {
        "type": "m.room.member",
        "state_key": user_id,
        "content": {"membership": "join", "displayname": name},
    }


def bridge(login_id: str, channel_id: str, receiver: str | None = None) -> dict:
    channel = {"id": channel_id, "displayname": "919800000000"}
    if receiver is not None:
        channel["fi.mau.receiver"] = receiver
    return {
        "type": "m.bridge",
        "state_key": f"fi.mau.whatsapp://{login_id}/{channel_id}",
        "content": {
            "fi.mau.login_id": login_id,
            "protocol": {"id": "whatsapp"},
            "channel": channel,
        },
    }


def message(event_id: str, sender: str, content: dict, **extra) -> dict:
    return {
        "type": "m.room.message",
        "event_id": event_id,
        "sender": sender,
        "content": content,
        **extra,
    }


async def connect(store, product, login_id, reference):
    return await store.create_connection(
        Scope(product), "whatsapp", "919800000000", reference, login_id
    )


def payloads(queue):
    return [job["payload"] for job in queue._jobs.values()]


def test_a_text_event_is_published_once_to_the_owning_product():
    cfg, store, queue = world()

    async def run():
        await connect(store, "acme", "login-a", "ref-acme")
        await connect(store, "other", "login-b", "ref-other")
        state = [bridge("login-a", "919811111111"), member(SENDER)]
        event = message("evt-1", SENDER, {"msgtype": "m.text", "body": "hello"})
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=state, timeline=[event],
        )
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=state, timeline=[event],
        )

    asyncio.run(run())
    assert len(queue._jobs) == 1
    [payload] = payloads(queue)
    assert payload["product_id"] == "acme"
    event = payload["event"]
    assert event["reference"] == "ref-acme"
    assert event["type"] == "message.received"
    assert event["data"]["eventId"] == "evt-1"
    assert event["data"]["senderPhone"] == "919811111111"
    assert event["data"]["text"] == "hello"
    assert event["data"]["participantPhones"] == ["919811111111"]
    assert event["data"]["mediaId"] is None
    dumped = json.dumps(payload)
    assert "ref-acme" in dumped
    assert "login-b" not in dumped


def test_a_lid_with_a_receiver_is_published_and_a_display_name_is_not():
    cfg, store, queue = world()

    async def run():
        await connect(store, "acme", "login-a", "ref-acme")
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=[bridge("login-a", "ABC", receiver="919822222222"), member(LID, "Ada")],
            timeline=[message("evt-lid", LID, {"msgtype": "m.text", "body": "from lid"})],
        )
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=[bridge("login-a", "ABC"), member(LID, "919822222222")],
            timeline=[message("evt-name", LID, {"msgtype": "m.text", "body": "from name"})],
        )

    asyncio.run(run())
    [payload] = payloads(queue)
    assert payload["event"]["data"]["eventId"] == "evt-lid"
    assert payload["event"]["data"]["senderPhone"] == "919822222222"


def test_a_direct_chat_without_a_login_field_uses_the_account_and_the_plus_name():
    cfg, store, queue = world()
    own = "@whatsapp_lid-111:connector.local"
    peer = "@whatsapp_lid-222:connector.local"
    state = [
        {
            "type": "m.bridge",
            "state_key": "connector.local/whatsapp",
            "content": {
                "protocol": {"id": "whatsapp"},
                "com.beeper.room_type": "dm",
                "channel": {"id": "222@lid", "fi.mau.receiver": "919800000000"},
            },
        },
        member(own, "Sarah (WA)"),
        member(peer, "+919811111111 (WA)"),
    ]

    async def run():
        await connect(store, "acme", "919800000000", "ref-acme")
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=state,
            timeline=[
                message("evt-out", own, {"msgtype": "m.text", "body": "from me"}),
                message("evt-in", peer, {"msgtype": "m.text", "body": "from them"}),
            ],
        )

    asyncio.run(run())
    sent = [job["payload"]["event"]["data"] for job in queue._jobs.values()]
    by_id = {item["eventId"]: item for item in sent}
    assert by_id["evt-out"]["senderPhone"] == "919800000000"
    assert by_id["evt-in"]["senderPhone"] == "919811111111"
    assert by_id["evt-out"]["participantPhones"] == ["919800000000", "919811111111"]
    assert "participantsIncomplete" not in by_id["evt-out"]


def test_the_account_profile_room_is_not_delivered():
    cfg, store, queue = world()
    own = "@whatsapp_lid-111:connector.local"
    state = [
        {
            "type": "m.bridge",
            "state_key": "connector.local/whatsapp",
            "content": {
                "protocol": {"id": "whatsapp"},
                "com.beeper.room_type": "dm",
                "channel": {"id": "111@lid", "fi.mau.receiver": "919800000000", "displayname": "Sarah (WA)"},
            },
        },
        member(own, "Sarah (WA)"),
    ]

    async def run():
        await connect(store, "acme", "919800000000", "ref-acme")
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=state,
            timeline=[message("evt-self", own, {"msgtype": "m.text", "body": "only me"})],
            cache={own: "919800000000"},
        )

    asyncio.run(run())
    assert queue._jobs == {}


def test_backfill_and_an_unrelated_login_are_dropped():
    cfg, store, queue = world()

    async def run():
        await connect(store, "acme", "login-a", "ref-acme")
        state = [bridge("login-a", "919811111111"), member(SENDER)]
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=state,
            timeline=[message(
                "evt-old", SENDER, {"msgtype": "m.text", "body": "old", "fi.mau.backfill": True},
            )],
        )
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=[bridge("login-z", "919811111111"), member(SENDER)],
            timeline=[message("evt-z", SENDER, {"msgtype": "m.text", "body": "nope"})],
        )

    asyncio.run(run())
    assert queue._jobs == {}


def test_an_image_gets_a_media_id_and_no_mxc_in_the_payload():
    cfg, store, queue = world()

    async def run():
        await connect(store, "acme", "login-a", "ref-acme")
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=[bridge("login-a", "919811111111"), member(SENDER)],
            timeline=[message("evt-img", SENDER, {
                "msgtype": "m.image",
                "body": "photo.png",
                "url": "mxc://connector.local/media1",
                "info": {"mimetype": "image/png"},
            })],
        )

    asyncio.run(run())
    [payload] = payloads(queue)
    data = payload["event"]["data"]
    assert data["msgtype"] == "image"
    assert data["mediaId"]
    assert data["mimeType"] == "image/png"
    assert data["filename"] == "photo.png"
    assert "mxc://" not in json.dumps(payload)
    pointer = asyncio.run(store.get_media_pointer(data["mediaId"]))
    assert pointer is not None
    assert pointer.mxc == "mxc://connector.local/media1"
    assert pointer.connection_id == payload["event"]["connectionId"]


def test_an_incomplete_room_is_still_delivered():
    cfg, store, queue = world()
    ghost = "@whatsapp_lid-MISSING:connector.local"

    async def run():
        await connect(store, "acme", "login-a", "ref-acme")
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=[
                bridge("login-a", "919811111111"),
                member(SENDER),
                member(ghost, "919833333333"),
            ],
            timeline=[message("evt-room", SENDER, {"msgtype": "m.text", "body": "hi"})],
        )

    asyncio.run(run())
    [payload] = payloads(queue)
    data = payload["event"]["data"]
    assert data["participantsIncomplete"] is True
    assert data["participantPhones"] == ["919811111111"]
    assert "919833333333" not in json.dumps(data)


def test_the_bot_and_notices_are_ignored():
    cfg, store, queue = world()

    async def run():
        await connect(store, "acme", "login-a", "ref-acme")
        state = [bridge("login-a", "919811111111"), member(SENDER)]
        await ingest_room(
            settings=cfg, store=store, queue=queue, room_id=ROOM,
            state_events=state,
            timeline=[
                message("evt-bot", "@connectorbot:connector.local", {"msgtype": "m.text", "body": "!wa"}),
                message("evt-note", SENDER, {"msgtype": "m.notice", "body": "notice"}),
            ],
        )

    asyncio.run(run())
    assert queue._jobs == {}


def test_send_uses_the_portal_and_returns_no_message_text():
    clear_portals()
    remember_portal("login-a", "919811111111", "!portal:connector.local")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.path.startswith("/_matrix/client/v3/rooms/")
        assert "919811111111" not in request.url.path
        assert json.loads(request.content) == {"msgtype": "m.text", "body": "hello secret"}
        return httpx.Response(200, json={"event_id": "$sent"})

    messaging = MautrixMessaging(settings(), transport=httpx.MockTransport(handler))
    credential = OAuthCredential("bridge-login", account_id="login-a")
    result = asyncio.run(send_action(messaging, credential, {"to": "919811111111", "text": "hello secret"}))
    assert result["messageId"] == "$sent"
    assert result["to"] == "919811111111"
    assert result["sentAt"]
    assert "hello secret" not in result.values()
    assert len(seen) == 1
    clear_portals()


def test_an_unknown_recipient_is_not_found_and_no_room_is_guessed():
    clear_portals()
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url.path))
        return httpx.Response(200, json={"next_batch": "s1", "rooms": {}})

    messaging = MautrixMessaging(settings(), transport=httpx.MockTransport(handler))
    credential = OAuthCredential("bridge-login", account_id="login-a")
    try:
        asyncio.run(messaging.send_message(credential, "919811111111", "hi"))
        raised = None
    except ConnectorError as error:
        raised = error
    assert raised is not None and raised.code == "NOT_FOUND"
    assert seen == ["/_matrix/client/v3/sync"]
    clear_portals()


def test_media_of_another_connection_is_not_found():
    cfg, store, _queue = world()
    expires = datetime.now(timezone.utc) + timedelta(hours=1)
    seen = []

    async def run():
        owner = await connect(store, "acme", "login-a", "ref-acme")
        other = await connect(store, "other", "login-b", "ref-other")
        await store.save_media_pointer(
            MediaPointer("ptr-1", owner.id, "mxc://connector.local/media1", "image/png", "a.png", expires)
        )

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(str(request.url))
            assert request.url.path == "/_matrix/client/v1/media/download/connector.local/media1"
            assert request.url.host == "synapse"
            assert "evil" not in str(request.url)
            return httpx.Response(200, content=b"png-bytes", headers={"content-type": "image/png"})

        messaging = MautrixMessaging(cfg, transport=httpx.MockTransport(handler))
        other_view = messaging.for_connection(store, other.id)
        try:
            await other_view.get_media(OAuthCredential("bridge-login", account_id="login-b"), "ptr-1")
            missing = None
        except ConnectorError as error:
            missing = error
        assert missing is not None and missing.code == "NOT_FOUND"
        assert seen == []
        own = messaging.for_connection(store, owner.id)
        file = await own.get_media(OAuthCredential("bridge-login", account_id="login-a"), "ptr-1")
        assert file.content == b"png-bytes"
        assert file.mime_type == "image/png"
        try:
            await own.get_media(OAuthCredential("bridge-login", account_id="login-a"), "https://evil.test/steal")
            leaked = None
        except ConnectorError as error:
            leaked = error
        assert leaked is not None and leaked.code == "NOT_FOUND"
        assert len(seen) == 1

    asyncio.run(run())


def test_message_send_replay_returns_one_result():
    client, _store = make_client()
    made = client.post(
        "/v1/connections/fake", headers=headers(), json={"connector": "whatsapp"}
    )
    assert made.status_code == 200, made.get_json()
    connection_id = made.get_json()["data"]["id"]
    body = {"to": "919800000000", "text": "hello secret"}
    call = {**headers(), "Idempotency-Key": "same-key"}
    url = f"/v1/connections/{connection_id}/actions/message.send"
    first = data(client.post(url, headers=call, json=body))
    second = data(client.post(url, headers=call, json=body))
    assert first == second
    assert "hello secret" not in json.dumps(first)
    conflict = client.post(
        url, headers=call, json={"to": "919800000001", "text": "other"}
    )
    assert_error(conflict, 409, "IDEMPOTENCY_CONFLICT")


def test_sync_starts_only_when_matrix_is_configured_and_fakes_are_off():
    assert sync_enabled(settings()) is True
    assert sync_enabled(settings(USE_FAKE_ADAPTERS="true")) is False
    assert sync_enabled(settings(MATRIX_BOT_ACCESS_TOKEN="")) is False
    assert sync_enabled(settings(MATRIX_HOMESERVER_URL="")) is False
    assert sync_enabled(settings(MATRIX_SERVER_NAME="")) is False
