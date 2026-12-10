"""Made-up CRM data. It stands in for both HubSpot and Salesforce."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from connector_service.adapters.pagination import page
from connector_service.core.credentials import Credential
from connector_service.core.crm import (
    ChangePage, Company, CompanyPage, Contact, ContactPage, Deal, DealPage,
)
from connector_service.core.errors import ConnectorError
from connector_service.ports.crm_service import CRMService


def _updated(day: int) -> datetime:
    return datetime(2026, 11, day, 9, 0, tzinfo=timezone.utc)


COMPANIES = [
    Company("FAKE-CO1", "Example Textiles", "example-textiles.example", "Manufacturing"),
    Company("FAKE-CO2", "Sample Logistics", "sample-logistics.example", "Transport"),
]
CONTACTS = [
    Contact("FAKE-CT1", "Priya Example", "priya@example.com", "+91 90000 00001", "FAKE-CO1", _updated(3)),
    Contact("FAKE-CT2", "Kabir Example", "kabir@example.com", None, "FAKE-CO2", _updated(12)),
    Contact("FAKE-CT3", "Nisha Example", "nisha@example.com", "+91 90000 00003", None, _updated(21)),
]
DEALS = [
    Deal("FAKE-D1", "Example Textiles renewal", "contractsent", Decimal("12000.50"), "INR",
         date(2026, 12, 31), "FAKE-CT1", "FAKE-CO1"),
    Deal("FAKE-D2", "Sample Logistics pilot", "appointmentscheduled", Decimal("4500"), "INR",
         date(2027, 1, 15), "FAKE-CT2", "FAKE-CO2"),
    Deal("FAKE-D3", "Example Textiles add-on", "closedwon", Decimal("800"), "INR",
         date(2026, 11, 20), "FAKE-CT1", "FAKE-CO1"),
]
SEARCH_PAGE_SIZE = 50  # the port gives search no limit
DEAL_PAGE_SIZE = 50


class FakeCRM(CRMService):
    async def list_contacts(
        self, credential: Credential, page_token: str | None = None, limit: int = 50
    ) -> ContactPage:
        return ContactPage(*page(CONTACTS, page_token, limit))

    async def get_contact(self, credential: Credential, contact_id: str) -> Contact:
        for contact in CONTACTS:
            if contact.id == contact_id:
                return contact
        raise ConnectorError("NOT_FOUND", "Contact not found")

    async def search_contacts(
        self,
        credential: Credential,
        email: str | None = None,
        name: str | None = None,
        page_token: str | None = None,
    ) -> ContactPage:
        found = [
            contact
            for contact in CONTACTS
            if (email is None or (contact.email or "").lower() == email.lower())
            and (name is None or name.lower() in contact.name.lower())
        ]
        return ContactPage(*page(found, page_token, SEARCH_PAGE_SIZE))

    async def list_companies(
        self, credential: Credential, page_token: str | None = None, limit: int = 50
    ) -> CompanyPage:
        return CompanyPage(*page(COMPANIES, page_token, limit))

    async def list_deals(
        self, credential: Credential, stage: str | None = None, page_token: str | None = None
    ) -> DealPage:
        found = [deal for deal in DEALS if stage is None or deal.stage == stage]
        return DealPage(*page(found, page_token, DEAL_PAGE_SIZE))

    async def list_changes(
        self, credential: Credential, kind: str, since: datetime, until: datetime,
        page_token: str | None = None,
    ) -> ChangePage:
        return ChangePage([])  # made-up data never changes
