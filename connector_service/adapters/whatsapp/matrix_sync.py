"""Sync the bridge bot. Runs in the worker, and only when fakes are off."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import quote

import httpx

from connector_service.application.whatsapp_events import ingest_room
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.task_queue_service import TaskQueueService

log = logging.getLogger("connector_service")
_TIMEOUT = 60


def sync_enabled(settings: Settings) -> bool:
    """The three Matrix settings, and not fake mode."""
    return (
        not settings.use_fake_adapters
        and bool(settings.matrix_homeserver_url.strip())
        and bool(settings.matrix_server_name.strip())
        and bool(settings.matrix_bot_access_token.strip())
    )


async def run_sync_once(
    settings: Settings,
    store: MetadataStoreService,
    queue: TaskQueueService,
    *,
    since: str | None = None,
    cache: dict[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout_ms: int = 0,
) -> str | None:
    if not sync_enabled(settings):
        return since
    body = await _get_json(
        settings,
        "/_matrix/client/v3/sync",
        params={"timeout": str(timeout_ms), **({"since": since} if since else {})},
        transport=transport,
    )
    rooms = body.get("rooms") if isinstance(body, dict) else None
    if not isinstance(rooms, dict):
        rooms = {}
    for room_id in (rooms.get("invite") or {}):
        await _join(settings, str(room_id), transport=transport)
    phones = cache if cache is not None else {}
    for room_id, joined in (rooms.get("join") or {}).items():
        if not isinstance(joined, dict):
            continue
        state = ((joined.get("state") or {}).get("events")) or []
        timeline = ((joined.get("timeline") or {}).get("events")) or []
        if not isinstance(state, list):
            state = []
        if not isinstance(timeline, list):
            timeline = []
        state = [event for event in state if isinstance(event, dict)]
        timeline = [event for event in timeline if isinstance(event, dict)]
        if _needs_room_members(state, timeline):
            full = await _room_state(settings, str(room_id), transport=transport)
            if full:
                state = full
        await ingest_room(
            settings=settings,
            store=store,
            queue=queue,
            room_id=str(room_id),
            state_events=[event for event in state if isinstance(event, dict)],
            timeline=timeline,
            cache=phones,
        )
    nxt = body.get("next_batch") if isinstance(body, dict) else None
    return nxt if isinstance(nxt, str) else since


async def sync_forever(
    settings: Settings,
    store: MetadataStoreService,
    queue: TaskQueueService,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    since = None
    cache: dict[str, str] = {}
    while True:
        try:
            since = await run_sync_once(
                settings, store, queue, since=since, cache=cache, transport=transport, timeout_ms=30000
            )
        except Exception as error:
            log.error("WhatsApp sync failed: %s", type(error).__name__)
            await asyncio.sleep(5)


def _needs_room_members(state: list[dict], timeline: list[dict]) -> bool:
    """Sync often omits the WhatsApp ghosts. The full room state has their numbers."""
    if not any(event.get("type") == "m.room.message" for event in timeline):
        return False
    for event in state:
        if event.get("type") != "m.room.member":
            continue
        if str(event.get("state_key") or "").startswith("@whatsapp_"):
            if (event.get("content") or {}).get("membership") == "join":
                return False
    return True


async def _room_state(
    settings: Settings, room_id: str, *, transport: httpx.AsyncBaseTransport | None,
) -> list[dict] | None:
    try:
        response = await _request(
            settings,
            "GET",
            f"/_matrix/client/v3/rooms/{quote(room_id, safe='')}/state",
            transport=transport,
        )
    except ConnectorError:
        return None
    if response.status_code >= 400:
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, list):
        return None
    return [event for event in body if isinstance(event, dict)]


async def _request(
    settings: Settings,
    method: str,
    path: str,
    *,
    params: dict | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.Response:
    token = settings.matrix_bot_access_token
    if not token or not settings.matrix_homeserver_url:
        raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request")
    try:
        async with httpx.AsyncClient(
            base_url=settings.matrix_homeserver_url,
            transport=transport,
            timeout=_TIMEOUT,
            follow_redirects=False,
        ) as client:
            return await client.request(
                method,
                path,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request") from None


async def _get_json(settings: Settings, path: str, *, params: dict, transport) -> dict:
    response = await _request(settings, "GET", path, params=params, transport=transport)
    if response.status_code >= 400:
        raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request")
    try:
        body = response.json()
    except ValueError:
        raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request") from None
    if not isinstance(body, dict):
        raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request")
    return body


async def _join(settings: Settings, room_id: str, *, transport) -> None:
    response = await _request(
        settings,
        "POST",
        f"/_matrix/client/v3/join/{quote(room_id, safe='')}",
        transport=transport,
    )
    if response.status_code >= 400:
        raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request")
