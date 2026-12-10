"""Graph subscription + message fetch for channel watches (Teams)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from connector_service.core.chat import ChatMessage, ChatUser, Subscription
from connector_service.core.credentials import Credential


class ChatWatchService(ABC):
    @abstractmethod
    async def subscribe(
        self,
        credential: Credential,
        target: str,
        notification_url: str,
        client_state: str,
        expires_at: datetime,
    ) -> Subscription: ...

    @abstractmethod
    async def renew(
        self, credential: Credential, subscription_id: str, expires_at: datetime
    ) -> Subscription: ...

    @abstractmethod
    async def unsubscribe(self, credential: Credential, subscription_id: str) -> None: ...

    @abstractmethod
    async def get_message(
        self,
        credential: Credential,
        target: str,
        message_id: str,
        reply_id: str | None = None,
    ) -> ChatMessage: ...

    @abstractmethod
    async def me(self, credential: Credential) -> ChatUser: ...

    @abstractmethod
    async def ensure_channel_access(self, credential: Credential, target: str) -> None:
        """Raise FORBIDDEN/NOT_FOUND if this credential cannot read the channel."""
