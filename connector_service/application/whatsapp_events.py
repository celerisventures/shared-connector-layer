"""Turn live Matrix room events into message.received. Backfill is dropped."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from connector_service.application.events import publish_event
from connector_service.application.whatsapp_portals import remember_portal
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.core.messaging import MediaPointer
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService

SEEN_SECONDS = 24 * 60 * 60
POINTER_TTL = timedelta(hours=24)
_BRIDGE_TYPES = ("m.bridge", "uk.half-shot.bridge")
_DIGITS = re.compile(r"^@whatsapp_(\d+):")
_LID = re.compile(r"^@whatsapp_lid-([^:]+):")
_LOGIN_IN_KEY = re.compile(r"^fi\.mau\.whatsapp://([^/]+)/")
# This bridge labels a number as "+917… (WA)". A contact name is not a number.
_PLUS_PHONE = re.compile(r"^\+(\d{10,15})(?:\s+\(WA\))?$")
_MSGTYPES = {"m.text": "text", "m.image": "image", "m.file": "file", "m.audio": "audio"}
_BACKFILL = ("fi.mau.backfill", "com.beeper.backfill", "com.beeper.backfilled")


def bot_user_id(settings: Settings) -> str:
    localpart = settings.matrix_bot_localpart.strip() or "connectorbot"
    return f"@{localpart}:{settings.matrix_server_name}"


def _bridge_events(state_events: list[dict]) -> list[dict]:
    return [event for event in state_events if event.get("type") in _BRIDGE_TYPES]


def _channel(event: dict) -> dict:
    content = event.get("content") or {}
    channel = content.get("channel")
    return channel if isinstance(channel, dict) else {}


def _explicit_login(event: dict) -> str | None:
    content = event.get("content") or {}
    for key in ("fi.mau.login_id", "com.beeper.bridge_login_id", "login_id"):
        value = content.get(key)
        if isinstance(value, str) and value:
            return value
    match = _LOGIN_IN_KEY.match(str(event.get("state_key") or ""))
    if match:
        return match.group(1)
    return None


def _lid_of(channel_id: str) -> str:
    if channel_id.endswith("@lid"):
        return channel_id[: -len("@lid")]
    return channel_id


def login_id_from_state(state_events: list[dict]) -> str | None:
    for event in _bridge_events(state_events):
        found = _explicit_login(event)
        if found:
            return found
    # This bridge has no login id field. The account number is fi.mau.receiver.
    for event in _bridge_events(state_events):
        receiver = _channel(event).get("fi.mau.receiver")
        if isinstance(receiver, str) and receiver.isdigit():
            return receiver
    return None


def remember_room_portals(room_id: str, state_events: list[dict]) -> None:
    login_id = login_id_from_state(state_events)
    if not login_id:
        return
    for event in _bridge_events(state_events):
        channel = (event.get("content") or {}).get("channel")
        if not isinstance(channel, dict):
            continue
        for value in (channel.get("id"), channel.get("fi.mau.receiver")):
            if isinstance(value, str) and value.isdigit() and value != login_id:
                remember_portal(login_id, value, room_id)
    for event in state_events:
        if event.get("type") != "m.room.member":
            continue
        phone = _plus_phone((event.get("content") or {}).get("displayname"))
        if phone and phone != login_id:
            remember_portal(login_id, phone, room_id)


def _plus_phone(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    match = _PLUS_PHONE.match(name.strip())
    return match.group(1) if match else None


def _display_phone(user_id: str, state_events: list[dict]) -> str | None:
    for event in state_events:
        if event.get("type") != "m.room.member" or str(event.get("state_key") or "") != user_id:
            continue
        return _plus_phone((event.get("content") or {}).get("displayname"))
    return None


def _dm_account_phone(lid_id: str, state_events: list[dict]) -> str | None:
    """In a direct chat the ghost that is not the chat id is the logged-in account."""
    account = None
    peer = None
    direct = False
    for event in _bridge_events(state_events):
        if _explicit_login(event):
            return None
        content = event.get("content") or {}
        if content.get("com.beeper.room_type") == "dm" or content.get("com.beeper.room_type.v2") == "dm":
            direct = True
        channel = _channel(event)
        receiver = channel.get("fi.mau.receiver")
        if isinstance(receiver, str) and receiver.isdigit():
            account = receiver
        channel_id = str(channel.get("id") or "")
        if channel_id.endswith("@lid"):
            peer = _lid_of(channel_id)
    if direct and account and peer and lid_id != peer:
        return account
    return None


def resolve_phone(user_id: str, state_events: list[dict], cache: dict[str, str]) -> str | None:
    """A number from the ghost id, fi.mau.receiver, or a "+…" display name."""
    cached = cache.get(user_id)
    if cached:
        return cached
    digits = _DIGITS.match(user_id)
    if digits:
        cache[user_id] = digits.group(1)
        return digits.group(1)
    lid = _LID.match(user_id)
    if not lid:
        return None
    lid_id = lid.group(1)
    for event in _bridge_events(state_events):
        if not _explicit_login(event):
            continue
        channel = _channel(event)
        channel_id = str(channel.get("id") or "")
        if channel_id != lid_id and _lid_of(channel_id) != lid_id:
            continue
        receiver = channel.get("fi.mau.receiver")
        if isinstance(receiver, str) and receiver.isdigit():
            cache[user_id] = receiver
            return receiver
    named = _display_phone(user_id, state_events)
    if named:
        cache[user_id] = named
        return named
    owned = _dm_account_phone(lid_id, state_events)
    if owned:
        cache[user_id] = owned
        return owned
    return None


def _backfill(event: dict) -> bool:
    for bag in (event.get("content") or {}, event.get("unsigned") or {}):
        if any(bag.get(key) for key in _BACKFILL):
            return True
    return False


def _members(state_events: list[dict], cache: dict[str, str]) -> tuple[list[str], bool]:
    phones: list[str] = []
    seen: set[str] = set()
    incomplete = False
    for event in state_events:
        if event.get("type") != "m.room.member":
            continue
        content = event.get("content") or {}
        if content.get("membership") != "join":
            continue
        user_id = str(event.get("state_key") or "")
        if not user_id.startswith("@whatsapp_"):
            continue
        phone = resolve_phone(user_id, state_events, cache)
        if phone is None:
            incomplete = True
            continue
        if phone not in seen:
            seen.add(phone)
            phones.append(phone)
    return phones, incomplete


async def claim_media(store: MetadataStoreService, connection_id: str, media_id: str) -> MediaPointer:
    pointer = await store.get_media_pointer(media_id)
    if pointer is None or pointer.connection_id != connection_id:
        raise ConnectorError("NOT_FOUND", "Not found")
    return pointer


async def ingest_room(
    *,
    settings: Settings,
    store: MetadataStoreService,
    queue: TaskQueueService,
    room_id: str,
    state_events: list[dict],
    timeline: list[dict],
    cache: dict[str, str] | None = None,
) -> None:
    """Publish live messages for the login that owns this room. One product per connection."""
    phones = cache if cache is not None else {}
    remember_room_portals(room_id, state_events)
    login_id = login_id_from_state(state_events)
    if not login_id:
        return
    connections = [
        connection
        for connection in await store.find_connections("whatsapp", login_id)
        if connection.status == "connected"
    ]
    if not connections:
        return
    bot = bot_user_id(settings)
    participants, incomplete = _members(state_events, phones)
    for event in timeline:
        if event.get("type") != "m.room.message":
            continue
        sender = str(event.get("sender") or "")
        if sender == bot or not sender.startswith("@whatsapp_"):
            continue
        content = event.get("content") or {}
        if content.get("msgtype") == "m.notice" or _backfill(event):
            continue
        relates = content.get("m.relates_to")
        if "m.new_content" in content or (
            isinstance(relates, dict) and relates.get("rel_type") == "m.replace"
        ):
            continue
        kind = _MSGTYPES.get(str(content.get("msgtype") or ""))
        if kind is None:
            continue
        sender_phone = resolve_phone(sender, state_events, phones)
        if sender_phone is None:
            continue
        # The account's own profile room has no other person in it.
        if sender_phone == login_id and set(participants) <= {login_id}:
            continue
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            continue
        media_id = mime = filename = None
        text = content.get("body") if kind == "text" else None
        if not isinstance(text, str):
            text = None
        if kind != "text":
            mxc = content.get("url")
            if not isinstance(mxc, str) or not mxc.startswith("mxc://"):
                continue
            info = content.get("info") if isinstance(content.get("info"), dict) else {}
            mime = info.get("mimetype") if isinstance(info.get("mimetype"), str) else None
            raw_name = content.get("filename") or content.get("body")
            filename = raw_name if isinstance(raw_name, str) else None
            media_id = uuid.uuid4().hex
        for connection in connections:
            lock = f"whatsapp-event:{connection.id}:{event_id}"
            token = await store.acquire_lock(lock, SEEN_SECONDS)
            if token is None:
                continue
            try:
                if media_id is not None:
                    pointer_id = uuid.uuid4().hex
                    await store.save_media_pointer(
                        MediaPointer(
                            pointer_id,
                            connection.id,
                            mxc,
                            mime or "application/octet-stream",
                            filename or "file",
                            datetime.now(timezone.utc) + POINTER_TTL,
                        )
                    )
                else:
                    pointer_id = None
                data = {
                    "eventId": event_id,
                    "senderPhone": sender_phone,
                    "participantPhones": list(participants),
                    "msgtype": kind,
                    "text": text,
                    "mediaId": pointer_id,
                    "mimeType": mime if kind != "text" else None,
                    "filename": filename if kind != "text" else None,
                }
                if incomplete:
                    data["participantsIncomplete"] = True
                await publish_event(
                    queue=queue,
                    settings=settings,
                    connection=connection,
                    event_type="message.received",
                    key=event_id,
                    data=data,
                )
            except Exception:
                await store.release_lock(lock, token)
                raise
