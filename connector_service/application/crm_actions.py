"""contact.list, contact.get, contact.search, company.list, deal.list. Read only."""

from __future__ import annotations

from connector_service.application import fields as f
from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.core.errors import ConnectorError
from connector_service.ports.crm_service import CRMService


async def list_contacts(crm: CRMService, credential, payload: dict):
    return await crm.list_contacts(
        credential, read.optional_text(payload, "pageToken"), read.limit(payload, 50)
    )


async def get_contact(crm: CRMService, credential, payload: dict):
    return await crm.get_contact(credential, read.text(payload, "contactId"))


async def search_contacts(crm: CRMService, credential, payload: dict):
    email = read.optional_text(payload, "email")
    name = read.optional_text(payload, "name")
    if email is None and name is None:
        raise ConnectorError("INVALID_INPUT", "Give an email or a name to search for")
    return await crm.search_contacts(credential, email, name, read.optional_text(payload, "pageToken"))


async def list_companies(crm: CRMService, credential, payload: dict):
    return await crm.list_companies(
        credential, read.optional_text(payload, "pageToken"), read.limit(payload, 50)
    )


async def list_deals(crm: CRMService, credential, payload: dict):
    return await crm.list_deals(
        credential, read.optional_text(payload, "stage"), read.optional_text(payload, "pageToken")
    )


for _connector in ("hubspot", "salesforce"):
    register_action(
        _connector, "contact.list", list_contacts, writes=False,
        returns="ContactPage", fields=[f.page_token(), f.limit()],
    )
    register_action(
        _connector, "contact.get", get_contact, writes=False,
        returns="Contact", fields=[f.text("contactId", required=True)],
    )
    register_action(
        _connector, "contact.search", search_contacts, writes=False,
        returns="ContactPage",
        fields=[
            f.text("email", note="Give an email address or a name"),
            f.text("name"),
            f.page_token(),
        ],
    )
    register_action(
        _connector, "company.list", list_companies, writes=False,
        returns="CompanyPage", fields=[f.page_token(), f.limit()],
    )
    register_action(
        _connector, "deal.list", list_deals, writes=False,
        returns="DealPage", fields=[f.text("stage"), f.page_token()],
    )
