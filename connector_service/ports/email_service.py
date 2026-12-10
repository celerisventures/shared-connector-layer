from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import OAuthCredential
from connector_service.core.email import (
    EmailDraft,
    EmailFilter,
    EmailMessage,
    EmailPage,
    ReplyDraft,
    SendResult,
    SyncPage,
)


class EmailService(ABC):
    """Mail provider.

    Message IDs are opaque. `list_new(cursor=None)` means "start from now" and
    imports no old mail; an expired cursor raises CURSOR_EXPIRED. Idempotency is
    handled by the application, not here.
    """

    @abstractmethod
    async def send(self, credential: OAuthCredential, draft: EmailDraft) -> SendResult: ...

    @abstractmethod
    async def reply(
        self, credential: OAuthCredential, message_id: str, draft: ReplyDraft
    ) -> SendResult: ...

    @abstractmethod
    async def get_message(self, credential: OAuthCredential, message_id: str) -> EmailMessage: ...

    @abstractmethod
    async def list_messages(
        self,
        credential: OAuthCredential,
        filters: EmailFilter,
        page_token: str | None = None,
        limit: int = 50,
    ) -> EmailPage: ...

    @abstractmethod
    async def list_new(
        self,
        credential: OAuthCredential,
        cursor: str | None = None,
        page_token: str | None = None,
    ) -> SyncPage: ...
