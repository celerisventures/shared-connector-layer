"""Salesforce as a CRMService (REST query API, read only).

Every filter becomes a SOQL string literal through `soql_string` or `soql_like`, and
every ID or page token must look like a Salesforce ID before it is used. Pages move by
the last record's ID, so no query locator is needed.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx

from connector_service.adapters.crm.salesforce_api import (
    run_query, soql_like, soql_string, unexpected,
)
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.crm import (
    Change, ChangePage, Company, CompanyPage, Contact, ContactPage, Deal, DealPage,
)
from connector_service.core.errors import ConnectorError
from connector_service.ports.crm_service import CRMService

CONTACT_QUERY = "SELECT Id, Name, Email, Phone, AccountId, LastModifiedDate FROM Contact"
COMPANY_QUERY = "SELECT Id, Name, Website, Industry FROM Account"
DEAL_QUERY = "SELECT Id, Name, StageName, Amount, CloseDate, AccountId FROM Opportunity"
MAX_PAGE = 200
DEAL_PAGE_SIZE = 50
SEARCH_PAGE_SIZE = 50
_ID = re.compile(r"[A-Za-z0-9]{15,18}")  # a Salesforce record ID


def _text(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _contact(row: dict) -> Contact:
    updated = _text(row.get("LastModifiedDate"))
    return Contact(
        row["Id"], _text(row.get("Name")) or "", _text(row.get("Email")), _text(row.get("Phone")),
        _text(row.get("AccountId")), datetime.fromisoformat(updated) if updated else None,
    )


def _company(row: dict) -> Company:
    website = _text(row.get("Website"))
    domain = None
    if website:
        host = urlsplit(website if "://" in website else f"//{website}").hostname
        domain = host.removeprefix("www.") if host else None
    return Company(row["Id"], _text(row.get("Name")) or "", domain, _text(row.get("Industry")))


def _deal(row: dict) -> Deal:
    amount, closes = row.get("Amount"), _text(row.get("CloseDate"))
    return Deal(
        row["Id"], _text(row.get("Name")) or "", _text(row.get("StageName")),
        Decimal(str(amount)) if amount is not None else None, None,  # see core/crm.py
        datetime.fromisoformat(closes).date() if closes else None,
        None, _text(row.get("AccountId")),
    )


CHANGES = {"contact": (CONTACT_QUERY, _contact), "deal": (DEAL_QUERY, _deal)}


def _moment(value: datetime) -> str:
    """A SOQL date-time literal, which is written without quotes."""
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SalesforceCRM(CRMService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _page(self, credential: Credential, select: str, conditions: list[str],
                    page_token: str | None, size: int, convert, page_type):
        if not isinstance(credential, OAuthCredential):  # e.g. a fake connection
            raise ConnectorError("NEEDS_RECONNECT", "Connect Salesforce to use this")
        if page_token is not None:
            if not _ID.fullmatch(page_token):
                raise ConnectorError("INVALID_INPUT", "Unknown page token")
            conditions = [*conditions, f"Id > {soql_string(page_token)}"]
        size = min(size, MAX_PAGE)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = await run_query(
            credential.instance_url, credential.access_token,
            f"{select}{where} ORDER BY Id LIMIT {size + 1}", self._transport,
        )
        try:
            items = [convert(row) for row in rows[:size]]
            more = len(rows) > size
            return page_type(items, rows[size - 1]["Id"] if more else None)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, InvalidOperation):
            raise unexpected() from None

    async def list_contacts(self, credential: Credential, page_token: str | None = None, limit: int = 50) -> ContactPage:
        return await self._page(credential, CONTACT_QUERY, [], page_token, limit, _contact, ContactPage)

    async def get_contact(self, credential: Credential, contact_id: str) -> Contact:
        if not _ID.fullmatch(contact_id):
            raise ConnectorError("NOT_FOUND", "Contact not found")
        page = await self._page(
            credential, CONTACT_QUERY, [f"Id = {soql_string(contact_id)}"], None, 1, _contact, ContactPage
        )
        if not page.items:
            raise ConnectorError("NOT_FOUND", "Contact not found")
        return page.items[0]

    async def search_contacts(
        self, credential: Credential, email: str | None = None, name: str | None = None,
        page_token: str | None = None,
    ) -> ContactPage:
        conditions = []
        if email:
            conditions.append(f"Email = {soql_string(email)}")
        if name:
            conditions.append(f"Name LIKE {soql_like(name)}")
        return await self._page(
            credential, CONTACT_QUERY, conditions, page_token, SEARCH_PAGE_SIZE, _contact, ContactPage
        )

    async def list_companies(self, credential: Credential, page_token: str | None = None, limit: int = 50) -> CompanyPage:
        return await self._page(credential, COMPANY_QUERY, [], page_token, limit, _company, CompanyPage)

    async def list_deals(self, credential: Credential, stage: str | None = None, page_token: str | None = None) -> DealPage:
        conditions = [f"StageName = {soql_string(stage)}"] if stage is not None else []
        return await self._page(credential, DEAL_QUERY, conditions, page_token, DEAL_PAGE_SIZE, _deal, DealPage)

    async def list_changes(
        self, credential: Credential, kind: str, since: datetime, until: datetime,
        page_token: str | None = None,
    ) -> ChangePage:
        query, convert = CHANGES[kind]
        # Contact's query already asks for LastModifiedDate; Opportunity's does not.
        extra = "CreatedDate" if "LastModifiedDate" in query else "CreatedDate, LastModifiedDate"
        select = query.replace(" FROM ", f", {extra} FROM ")
        window = [f"LastModifiedDate > {_moment(since)}", f"LastModifiedDate <= {_moment(until)}"]

        def change(row: dict) -> Change:
            return Change(
                convert(row), datetime.fromisoformat(row["CreatedDate"]),
                datetime.fromisoformat(row["LastModifiedDate"]),
            )

        return await self._page(credential, select, window, page_token, MAX_PAGE, change, ChangePage)
