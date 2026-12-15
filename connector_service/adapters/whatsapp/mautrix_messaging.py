"""Send and download through the homeserver the worker already trusts. No guessed rooms."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from connector_service.application.whatsapp_events import claim_media, remember_room_portals
from connector_service.application.whatsapp_portals import portal_room
from connector_service.config.settings import Settings
from connector_service.core.credentials import Credential
from connector_service.core.errors import ConnectorError
from connector_service.core.messaging import MediaFile, SentMessage
from connector_service.ports.messaging_service import MessagingService
from connector_service.ports.metadata_store_service import MetadataStoreService

_TIMEOUT = 30


def _failed() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request")


def _unknown() -> ConnectorError:
    return ConnectorError(
        "OUTCOME_UNKNOWN", "WhatsApp may have sent the message. Check before trying again"
    )


class MautrixMessaging(MessagingService):
    def __init__(
        self,
        settings: Settings,
        *,
        store: MetadataStoreService | None = None,
        connection_id: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._store = store
        self._connection_id = connection_id
        self._transport = transport

    def for_connection(self, store: MetadataStoreService, connection_id: str) -> "MautrixMessaging":
        return MautrixMessaging(
            self._settings, store=store, connection_id=connection_id, transport=self._transport
        )

    async def send_message(self, credential: Credential, to: str, text: str) -> SentMessage:
        login_id = getattr(credential, "account_id", None)
        if not isinstance(login_id, str) or not login_id:
            raise ConnectorError("NOT_FOUND", "Not found")
        room_id = portal_room(login_id, to) or await self._find_portal(login_id, to)
        if room_id is None:
            raise ConnectorError("NOT_FOUND", "Not found")
        txn = uuid.uuid4().hex
        response = await self._request(
            "PUT",
            f"/_matrix/client/v3/rooms/{quote(room_id, safe='')}/send/m.room.message/{txn}",
            json_body={"msgtype": "m.text", "body": text},
            writes=True,
        )
        event_id = self._object(response).get("event_id")
        if not isinstance(event_id, str) or not event_id:
            raise _failed()
        return SentMessage(event_id, to, datetime.now(timezone.utc))

    async def get_media(self, credential: Credential, media_id: str) -> MediaFile:
        if self._store is None or not self._connection_id:
            raise ConnectorError("NOT_FOUND", "Not found")
        pointer = await claim_media(self._store, self._connection_id, media_id)
        server, media = _mxc_parts(pointer.mxc)
        response = await self._request(
            "GET",
            f"/_matrix/client/v1/media/download/{quote(server, safe='')}/{quote(media, safe='')}",
        )
        if response.status_code >= 400:
            raise _failed()
        header = response.headers.get("content-type", "")
        mime = header.split(";", 1)[0].strip() or pointer.mime_type
        return MediaFile(mime, pointer.filename, response.content)

    async def _find_portal(self, login_id: str, phone: str) -> str | None:
        response = await self._request("GET", "/_matrix/client/v3/sync", params={"timeout": "0"})
        body = self._object(response)
        rooms = (body.get("rooms") or {}).get("join") or {}
        if isinstance(rooms, dict):
            for room_id, joined in rooms.items():
                if not isinstance(joined, dict):
                    continue
                state = ((joined.get("state") or {}).get("events")) or []
                remember_room_portals(
                    str(room_id), [event for event in state if isinstance(event, dict)]
                )
        return portal_room(login_id, phone)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json_body: dict | None = None,
        writes: bool = False,
    ) -> httpx.Response:
        base = self._settings.matrix_homeserver_url.strip()
        token = self._settings.matrix_bot_access_token
        if not base or not token:
            raise _failed()
        try:
            async with httpx.AsyncClient(
                base_url=base, transport=self._transport, timeout=_TIMEOUT, follow_redirects=False
            ) as client:
                return await client.request(
                    method,
                    path,
                    params=params,
                    json=json_body,
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.TimeoutException:
            raise (_unknown() if writes else _failed()) from None
        except httpx.HTTPError:
            raise _failed() from None

    def _object(self, response: httpx.Response) -> dict:
        if response.status_code == 404:
            raise ConnectorError("NOT_FOUND", "Not found")
        if response.status_code >= 400:
            raise _failed()
        try:
            body = response.json()
        except ValueError:
            raise _failed() from None
        if not isinstance(body, dict):
            raise _failed()
        return body


def _mxc_parts(mxc: str) -> tuple[str, str]:
    if not isinstance(mxc, str) or not mxc.startswith("mxc://"):
        raise ConnectorError("NOT_FOUND", "Not found")
    server, sep, media = mxc[len("mxc://") :].partition("/")
    if not sep or not server or not media or "/" in media:
        raise ConnectorError("NOT_FOUND", "Not found")
    return server, media
