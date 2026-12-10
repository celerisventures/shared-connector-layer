"""CRM types, read only. Shaped from HubSpot and Salesforce documentation (6 December).

Both vendors fit these fields; where one lacks a value it is None:
- Contact.name: HubSpot firstname + lastname; Salesforce Contact.Name.
- Contact.company_id: HubSpot associated company id; Salesforce Contact.AccountId.
- Company.domain: HubSpot domain; Salesforce Account.Website, host only.
- Deal.stage: the vendor's own stage value, passed through (HubSpot stage id such as
  "closedwon"; Salesforce StageName). deal.list's `stage` filter takes the same value.
- Deal.amount: Decimal (replies carry it as text, so no rounding). Deal.currency: HubSpot
  deal_currency_code; Salesforce CurrencyIsoCode, None when the org has one currency.
- Deal.contact_id: HubSpot's first associated contact; None for Salesforce (a deal links
  to contacts through contact roles, which this version does not read).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class Contact:
    id: str
    name: str
    email: str | None = None
    phone: str | None = None
    company_id: str | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class Company:
    id: str
    name: str
    domain: str | None = None
    industry: str | None = None


@dataclass(frozen=True)
class Deal:
    id: str
    name: str
    stage: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    close_date: date | None = None
    contact_id: str | None = None
    company_id: str | None = None


@dataclass(frozen=True)
class ContactPage:
    items: list[Contact]
    next_page_token: str | None = None


@dataclass(frozen=True)
class CompanyPage:
    items: list[Company]
    next_page_token: str | None = None


@dataclass(frozen=True)
class DealPage:
    items: list[Deal]
    next_page_token: str | None = None


@dataclass(frozen=True)
class Change:
    record: Contact | Deal
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ChangePage:
    items: list[Change]
    next_page_token: str | None = None
