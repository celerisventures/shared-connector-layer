from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import Credential
from connector_service.core.messaging import MediaFile, SentMessage


class MessagingService(ABC):
    """Send a live message and fetch a file the service already pointed at."""

    @abstractmethod
    async def send_message(self, credential: Credential, to: str, text: str) -> SentMessage: ...

    @abstractmethod
    async def get_media(self, credential: Credential, media_id: str) -> MediaFile: ...
