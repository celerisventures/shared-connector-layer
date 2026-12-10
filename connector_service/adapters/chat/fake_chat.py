"""Made-up chat data. Nothing is sent anywhere."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from connector_service.adapters.pagination import page
from connector_service.core.chat import Channel, ChannelPage, ChatUser, SentMessage
from connector_service.core.credentials import Credential
from connector_service.core.errors import ConnectorError
from connector_service.ports.chat_service import ChatService

CHANNELS = [
    Channel("FAKE-C1", "fake-general"),
    Channel("FAKE-C2", "fake-hr"),
    Channel("FAKE-C3", "fake-random"),
]
USERS = [
    ChatUser("FAKE-U1", "Asha Example", "asha@example.com"),
    ChatUser("FAKE-U2", "Ravi Example", "ravi@example.com"),
]


class FakeChat(ChatService):
    async def send_message(self, credential: Credential, target: str, text: str) -> SentMessage:
        if target not in {channel.id for channel in CHANNELS}:
            raise ConnectorError("NOT_FOUND", "Channel not found")
        return SentMessage(f"FAKE-{uuid.uuid4().hex}", target, datetime.now(timezone.utc))

    async def list_channels(
        self, credential: Credential, page_token: str | None = None, limit: int = 100
    ) -> ChannelPage:
        return ChannelPage(*page(CHANNELS, page_token, limit))

    async def find_user_by_email(self, credential: Credential, email: str) -> ChatUser:
        for user in USERS:
            if user.email == email.strip().lower():
                return user
        raise ConnectorError("NOT_FOUND", "User not found")
