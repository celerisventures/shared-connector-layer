"""mautrix provisioning API. Pairing, status, and logout. No management room."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.bridge_login_service import (
    BridgeLoginService,
    FinishedPairing,
    StartedPairing,
)

_TIMEOUT = 60
_CONNECTED = {"CONNECTED"}
_PENDING = {"CONNECTING", "BACKFILLING", "TRANSIENT_DISCONNECT", "STARTING", "PAIRING"}


def _failed() -> ConnectorError:
    return ConnectorError("PROVIDER_ERROR", "WhatsApp could not complete the request")


class MautrixProvisioning(BridgeLoginService):
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport

    def _bot(self) -> str:
        name = self._settings.matrix_server_name.strip()
        if not name:
            raise _failed()
        localpart = self._settings.matrix_bot_localpart.strip() or "connectorbot"
        return f"@{localpart}:{name}"

    async def _send(
        self, method: str, path: str, body: dict | None = None, params: dict | None = None,
    ) -> httpx.Response:
        base = self._settings.mautrix_provisioning_url.strip()
        secret = self._settings.mautrix_provisioning_secret
        if not base or not secret:
            raise _failed()
        try:
            async with httpx.AsyncClient(
                base_url=base, transport=self._transport, timeout=_TIMEOUT, follow_redirects=False
            ) as client:
                query = {"user_id": self._bot()}
                if params:
                    query.update(params)
                return await client.request(
                    method,
                    path,
                    params=query,
                    json=body,
                    headers={"Authorization": f"Bearer {secret}"},
                )
        except httpx.HTTPError:
            raise _failed() from None

    def _object(self, response: httpx.Response) -> dict:
        if response.status_code >= 400:
            raise _failed()
        try:
            body = response.json()
        except ValueError:
            raise _failed() from None
        if not isinstance(body, dict):
            raise _failed()
        return body

    async def start_pairing(self, phone: str) -> StartedPairing:
        user_id = self._bot()
        started = self._object(
            await self._send(
                "POST",
                "/_matrix/provision/v3/login/start/phone",
                {"user_id": user_id},
            )
        )
        login_id = started.get("login_id")
        if not isinstance(login_id, str) or not login_id:
            raise _failed()
        if started.get("type") == "display_and_wait":
            return _started(login_id, started)
        step_id = started.get("step_id")
        if not isinstance(step_id, str) or not step_id:
            raise _failed()
        stepped = self._object(
            await self._send(
                "POST",
                f"/_matrix/provision/v3/login/step/{quote(login_id, safe='')}/{quote(step_id, safe='')}/user_input",
                {"phone_number": phone},
            )
        )
        return _started(login_id, stepped)

    async def wait_for_pairing(self, login_id: str, step_id: str, txn_id: str) -> FinishedPairing:
        params = {}
        if txn_id:
            params["txn_id"] = txn_id
        response = await self._send(
            "POST",
            f"/_matrix/provision/v3/login/step/{quote(login_id, safe='')}/{quote(step_id, safe='')}/display_and_wait",
            {},
            params=params,
        )
        if response.status_code == 404:
            return FinishedPairing("expired")
        body = self._object(response)
        if body.get("type") == "complete":
            complete = body.get("complete") if isinstance(body.get("complete"), dict) else {}
            user_login_id = complete.get("user_login_id")
            if not isinstance(user_login_id, str) or not user_login_id:
                raise _failed()
            return FinishedPairing("connected", user_login_id)
        if body.get("type") == "display_and_wait":
            return FinishedPairing("pending")
        raise _failed()

    async def login_status(self, login_id: str) -> str:
        body = self._object(await self._send("GET", "/_matrix/provision/v3/logins"))
        logins = body.get("logins")
        if isinstance(logins, list):
            for item in logins:
                if not isinstance(item, dict):
                    continue
                found = item.get("id") or item.get("login_id")
                if str(found) != login_id:
                    continue
                return _map_state(item.get("state") or item.get("state_event"))
            return "logged_out"
        ids = body.get("login_ids")
        if isinstance(ids, list) and login_id in {str(item) for item in ids}:
            return "connected"
        return "logged_out"

    async def logout(self, login_id: str) -> None:
        response = await self._send(
            "POST",
            f"/_matrix/provision/v3/logout/{quote(login_id, safe='')}",
            {},
        )
        if response.status_code in (200, 204, 404):
            return
        self._object(response)


def _started(login_id: str, body: dict) -> StartedPairing:
    return StartedPairing(
        login_id,
        _pairing_code(body),
        str(body.get("step_id") or ""),
        str(body.get("txn_id") or ""),
    )


def _pairing_code(body: dict) -> str:
    display = body.get("display_and_wait")
    if body.get("type") != "display_and_wait" or not isinstance(display, dict):
        raise _failed()
    code = display.get("data")
    if not isinstance(code, str) or not code.strip():
        raise _failed()
    return code


def _map_state(state: object) -> str:
    if isinstance(state, dict):
        state = state.get("state_event")
    name = str(state or "").upper()
    if name in _CONNECTED:
        return "connected"
    if name in _PENDING:
        return "pending"
    return "logged_out"
