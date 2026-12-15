"""Asking an issue tracker to call us about projects."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from connector_service.core.credentials import Credential
from connector_service.core.issues import IssueWebhook


class IssueWatchService(ABC):
    @abstractmethod
    async def register_webhook(
        self, credential: Credential, url: str, projects: tuple[str, ...]
    ) -> IssueWebhook: ...

    @abstractmethod
    async def refresh_webhook(self, credential: Credential, webhook_id: str) -> datetime:
        """The new expiry. Unknown ids are ignored, so check list_webhooks first."""

    @abstractmethod
    async def delete_webhook(self, credential: Credential, webhook_id: str) -> None: ...

    @abstractmethod
    async def list_webhooks(self, credential: Credential) -> list[str]:
        """Every webhook this app holds for this account on this site."""
