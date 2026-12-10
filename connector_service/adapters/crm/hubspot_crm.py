"""HubSpot as a CRMService (CRM API v3, read only)."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import httpx

from connector_service.adapters.crm.hubspot_api import call_crm, unexpected
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.crm import (
    Change, ChangePage, Company, CompanyPage, Contact, ContactPage, Deal, DealPage,
)
from connector_service.core.errors import ConnectorError
from connector_service.ports.crm_service import CRMService

CONTACTS = "/crm/v3/objects/contacts"
COMPANIES = "/crm/v3/objects/companies"
DEALS = "/crm/v3/objects/deals"
CONTACT_FIELDS = ["firstname", "lastname", "email", "phone", "associatedcompanyid", "lastmodifieddate"]
COMPANY_FIELDS = ["name", "domain", "industry"]
DEAL_FIELDS = ["dealname", "dealstage", "amount", "closedate", "deal_currency_code"]
MAX_LIST = 100  # HubSpot's cap for a list call
SEARCH_PAGE_SIZE = 50
_ID = re.compile(r"[0-9]{1,30}")  # HubSpot record IDs are numbers: nothing else can reach the path


def _text(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _time(value) -> datetime | None:
    return datetime.fromisoformat(value) if _text(value) else None


def _first_association(record: dict, kind: str) -> str | None:
    results = ((record.get("associations") or {}).get(kind) or {}).get("results") or []
    return str(results[0]["id"]) if results else None


def _contact(record: dict) -> Contact:
    p = record.get("properties") or {}
    name = " ".join(part for part in (_text(p.get("firstname")), _text(p.get("lastname"))) if part)
    return Contact(
        str(record["id"]), name, _text(p.get("email")), _text(p.get("phone")),
        _text(p.get("associatedcompanyid")), _time(p.get("lastmodifieddate") or record.get("updatedAt")),
    )


def _company(record: dict) -> Company:
    p = record.get("properties") or {}
    return Company(str(record["id"]), _text(p.get("name")) or "", _text(p.get("domain")), _text(p.get("industry")))


def _deal(record: dict) -> Deal:
    p = record.get("properties") or {}
    amount = _text(p.get("amount"))
    close = _time(p.get("closedate"))
    return Deal(
        str(record["id"]), _text(p.get("dealname")) or "", _text(p.get("dealstage")),
        Decimal(amount) if amount else None, _text(p.get("deal_currency_code")),
        close.date() if close else None,
        _first_association(record, "contacts"), _first_association(record, "companies"),
    )


# kind -> (path, fields, the property that holds the last change, converter)
CHANGES = {
    "contact": (CONTACTS, CONTACT_FIELDS, "lastmodifieddate", _contact),
    "deal": (DEALS, DEAL_FIELDS, "hs_lastmodifieddate", _deal),
}


def _millis(moment: datetime) -> str:
    return str(int(moment.timestamp() * 1000))


def _convert(body: dict, convert, page_type):
    """The records and the next page's token, as `page_type`."""
    try:
        items = [convert(record) for record in body["results"]]
        after = ((body.get("paging") or {}).get("next") or {}).get("after")
        return page_type(items, str(after) if after else None)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, InvalidOperation):
        raise unexpected() from None


class HubSpotCRM(CRMService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _call(self, credential: Credential, method: str, path: str, **kwargs) -> dict:
        if not isinstance(credential, OAuthCredential):  # e.g. a fake connection
            raise ConnectorError("NEEDS_RECONNECT", "Connect HubSpot to use this")
        return await call_crm(
            method, path, token=credential.access_token, transport=self._transport, **kwargs
        )

    async def _list(self, credential, path, fields, page_token, limit, convert, page_type, extra=None):
        params = {"limit": str(min(limit, MAX_LIST)), "properties": ",".join(fields), **(extra or {})}
        if page_token:
            params["after"] = page_token
        body = await self._call(credential, "GET", path, params=params)
        return _convert(body, convert, page_type)

    async def _search(self, credential, path, fields, groups, page_token, convert, page_type):
        sent = {"filterGroups": groups, "properties": fields, "limit": SEARCH_PAGE_SIZE}
        if page_token:
            sent["after"] = page_token
        body = await self._call(credential, "POST", f"{path}/search", json=sent)
        return _convert(body, convert, page_type)

    async def list_contacts(self, credential: Credential, page_token: str | None = None, limit: int = 50) -> ContactPage:
        return await self._list(credential, CONTACTS, CONTACT_FIELDS, page_token, limit, _contact, ContactPage)

    async def get_contact(self, credential: Credential, contact_id: str) -> Contact:
        if not _ID.fullmatch(contact_id):
            raise ConnectorError("NOT_FOUND", "Contact not found")
        body = await self._call(
            credential, "GET", f"{CONTACTS}/{contact_id}", params={"properties": ",".join(CONTACT_FIELDS)}
        )
        try:
            return _contact(body)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise unexpected() from None

    async def search_contacts(
        self, credential: Credential, email: str | None = None, name: str | None = None,
        page_token: str | None = None,
    ) -> ContactPage:
        # Values only ever travel as JSON strings, so they can't change the filter's shape.
        must = [{"propertyName": "email", "operator": "EQ", "value": email}] if email else []
        words = (name or "").split()
        if not words:
            groups = [{"filters": must}]
        elif len(words) == 1:  # one word: a first name or a last name
            groups = [
                {"filters": [*must, {"propertyName": field, "operator": "CONTAINS_TOKEN", "value": f"*{words[0]}*"}]}
                for field in ("firstname", "lastname")
            ]
        else:  # first word in the first name and last word in the last name
            groups = [{"filters": [
                *must,
                {"propertyName": "firstname", "operator": "CONTAINS_TOKEN", "value": f"*{words[0]}*"},
                {"propertyName": "lastname", "operator": "CONTAINS_TOKEN", "value": f"*{words[-1]}*"},
            ]}]
        return await self._search(credential, CONTACTS, CONTACT_FIELDS, groups, page_token, _contact, ContactPage)

    async def list_companies(self, credential: Credential, page_token: str | None = None, limit: int = 50) -> CompanyPage:
        return await self._list(credential, COMPANIES, COMPANY_FIELDS, page_token, limit, _company, CompanyPage)

    async def list_deals(self, credential: Credential, stage: str | None = None, page_token: str | None = None) -> DealPage:
        if stage is None:
            return await self._list(
                credential, DEALS, DEAL_FIELDS, page_token, SEARCH_PAGE_SIZE, _deal, DealPage,
                extra={"associations": "contacts,companies"},
            )
        # Search results carry no associations, so a stage filter leaves the two IDs empty.
        groups = [{"filters": [{"propertyName": "dealstage", "operator": "EQ", "value": stage}]}]
        return await self._search(credential, DEALS, DEAL_FIELDS, groups, page_token, _deal, DealPage)

    async def list_changes(
        self, credential: Credential, kind: str, since: datetime, until: datetime,
        page_token: str | None = None,
    ) -> ChangePage:
        path, fields, modified, convert = CHANGES[kind]
        groups = [{"filters": [
            {"propertyName": modified, "operator": "GT", "value": _millis(since)},
            {"propertyName": modified, "operator": "LTE", "value": _millis(until)},
        ]}]

        def change(record: dict) -> Change:
            return Change(
                convert(record), datetime.fromisoformat(record["createdAt"]),
                datetime.fromisoformat(record["updatedAt"]),
            )

        return await self._search(credential, path, fields, groups, page_token, change, ChangePage)
