from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.chat import ChannelPage, ChatUser, SentMessage
from connector_service.core.credentials import Credential


class ChatService(ABC):
    """Team chat. The caller passes a ready credential; adapters never read the database."""

    @abstractmethod
    async def send_message(self, credential: Credential, target: str, text: str) -> SentMessage: ...

    @abstractmethod
    async def list_channels(
        self, credential: Credential, page_token: str | None = None, limit: int = 100
    ) -> ChannelPage: ...

    @abstractmethod
    async def find_user_by_email(self, credential: Credential, email: str) -> ChatUser: ...
