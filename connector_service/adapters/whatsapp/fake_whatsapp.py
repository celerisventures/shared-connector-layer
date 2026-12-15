"""Made-up WhatsApp. Fake mode never calls Synapse or mautrix."""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timezone

from connector_service.core.credentials import Credential
from connector_service.core.errors import ConnectorError
from connector_service.core.messaging import MediaFile, SentMessage
from connector_service.ports.bridge_login_service import (
    BridgeLoginService,
    FinishedPairing,
    StartedPairing,
)
from connector_service.ports.messaging_service import MessagingService

# 1x1 PNG. The bytes are a picture, not a credential.
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class FakeWhatsApp(MessagingService, BridgeLoginService):
    logouts: list[str] = []
    fail_logout = False

    async def send_message(self, credential: Credential, to: str, text: str) -> SentMessage:
        return SentMessage(f"FAKE-{uuid.uuid4().hex[:12]}", to, datetime.now(timezone.utc))

    async def get_media(self, credential: Credential, media_id: str) -> MediaFile:
        if media_id != "fake-media":
            raise ConnectorError("NOT_FOUND", "Not found")
        return MediaFile("image/png", "fake.png", _PNG)

    async def start_pairing(self, phone: str) -> StartedPairing:
        return StartedPairing("fake-login", "FAKE-CODE")

    async def wait_for_pairing(self, login_id: str, step_id: str, txn_id: str) -> FinishedPairing:
        return FinishedPairing("connected", login_id)

    async def login_status(self, login_id: str) -> str:
        return "connected"

    async def logout(self, login_id: str) -> None:
        if type(self).fail_logout:
            raise ConnectorError("PROVIDER_ERROR", "WhatsApp could not log out")
        type(self).logouts.append(login_id)
