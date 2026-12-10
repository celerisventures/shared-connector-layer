from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from connector_service.core.credentials import Credential
from connector_service.core.crm import ChangePage, Contact, ContactPage, CompanyPage, DealPage


class CRMService(ABC):
    """CRM, read only. Create and update are not part of this port."""

    @abstractmethod
    async def list_contacts(
        self, credential: Credential, page_token: str | None = None, limit: int = 50
    ) -> ContactPage: ...

    @abstractmethod
    async def get_contact(self, credential: Credential, contact_id: str) -> Contact: ...

    @abstractmethod
    async def search_contacts(
        self,
        credential: Credential,
        email: str | None = None,
        name: str | None = None,
        page_token: str | None = None,
    ) -> ContactPage: ...

    @abstractmethod
    async def list_companies(
        self, credential: Credential, page_token: str | None = None, limit: int = 50
    ) -> CompanyPage: ...

    @abstractmethod
    async def list_deals(
        self, credential: Credential, stage: str | None = None, page_token: str | None = None
    ) -> DealPage: ...

    @abstractmethod
    async def list_changes(
        self, credential: Credential, kind: str, since: datetime, until: datetime,
        page_token: str | None = None,
    ) -> ChangePage:
        """`kind` is "contact" or "deal": those changed after `since`, up to `until`."""
