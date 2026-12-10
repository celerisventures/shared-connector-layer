"""Finding what changed in a CRM and telling the product."""

import asyncio
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from connector_service.adapters.crm.hubspot_crm import HubSpotCRM
from connector_service.adapters.crm.salesforce_crm import SalesforceCRM
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.memory_task_queue import MemoryTaskQueue
from connector_service.application.crm_events import poll, queue_polls
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.connections import Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.crm import Change, ChangePage, Contact, Deal
from connector_service.core.errors import ConnectorError
from connector_service.tests.test_hubspot import CONTACT, DEAL, make
from connector_service.tests.test_salesforce import CONTACT_ROW, CRED as SF_CRED, DEAL_ROW, rows

run = asyncio.run
START = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)


def at(minutes):
    return START + timedelta(minutes=minutes)


class StubCRM:
    def __init__(self):
        self.changes = {"contact": [], "deal": []}
        self.asked, self.error = [], None

    async def list_changes(self, credential, kind, since, until, page_token=None):
        self.asked.append((kind, since, until, page_token))
        if self.error:
            raise self.error
        found = [c for c in self.changes[kind] if since < c.updated_at <= until]
        start = int(page_token or 0)  # one record a page
        more = str(start + 1) if start + 1 < len(found) else None
        return ChangePage(found[start:start + 1], more)


class World:
    def __init__(self):
        products = ",".join(f"{p}:{hashlib.sha256(p.encode()).hexdigest()}" for p in ("voicelink", "quiet"))
        self.settings = load_settings({
            "APP_ENV": "test", "PRODUCTS": products,
            "WEBHOOK_URL_VOICELINK": "http://v.test/e", "WEBHOOK_SECRET_VOICELINK": "v" * 40,
        })
        self.store = MemoryMetadataStore()
        self.queue = MemoryTaskQueue()
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.crm = StubCRM()
        self.adapters = AdapterRegistry()
        self.adapters.register("hubspot", real=lambda: self.crm)

    def connect(self, connector="hubspot", product="voicelink", label="acme", reference="r1"):
        connection = run(self.store.create_connection(Scope(product), connector, label, reference))
        run(self.secrets.save(connection.id, OAuthCredential("token")))
        return connection

    def poll(self, connection, minute):
        run(poll(
            settings=self.settings, store=self.store, secrets=self.secrets, queue=self.queue,
            adapters=self.adapters, oauth_adapters=AdapterRegistry(),
            scope=connection.scope, connection_id=connection.id, now=at(minute),
        ))

    def events(self):
        return [job["payload"]["event"] for job in self.queue._jobs.values() if job["type"] == "event.deliver"]


def contact(created, updated, ident="c1"):
    return Change(Contact(ident, "Priya", updated_at=at(updated)), at(created), at(updated))


@pytest.fixture
def world():
    return World()


def test_the_first_look_only_marks_the_starting_point(world):
    connection = world.connect()
    world.crm.changes["contact"] = [contact(-60, -30)]
    world.poll(connection, 0)
    assert world.events() == [] and world.crm.asked == []


def test_new_and_changed_records_become_events_once(world):
    connection = world.connect()
    world.poll(connection, 0)
    world.crm.changes["contact"] = [contact(1, 1, "new"), contact(-60, 2, "old")]
    world.crm.changes["deal"] = [Change(
        Deal("d1", "Renewal", "closedwon", Decimal("12000.50"), "INR"), at(-60), at(2)
    )]
    world.poll(connection, 5)
    world.poll(connection, 6)  # nothing further changed

    found = {(e["type"], e["data"]["id"]) for e in world.events()}
    assert found == {("contact.created", "new"), ("contact.updated", "old"), ("deal.updated", "d1")}
    assert len(world.events()) == 3
    deal = next(e for e in world.events() if e["type"] == "deal.updated")
    assert (deal["data"]["amount"], deal["data"]["stage"]) == ("12000.50", "closedwon")
    assert (deal["connectionId"], deal["reference"]) == (connection.id, "r1")
    json.dumps(world.events())


def test_the_newest_minute_is_left_for_the_next_look(world):
    connection = world.connect()
    world.poll(connection, 0)
    world.crm.changes["contact"] = [contact(4.5, 4.5)]
    world.poll(connection, 5)
    assert world.events() == []
    world.poll(connection, 6)
    assert len(world.events()) == 1


def test_a_failed_look_is_repeated_from_the_same_point(world):
    connection = world.connect()
    world.poll(connection, 0)
    world.crm.changes["contact"] = [contact(1, 1)]
    world.crm.error = ConnectorError("RATE_LIMITED", "slow down")
    world.poll(connection, 5)  # no exception: the next look tries again
    world.crm.error = None
    world.poll(connection, 6)
    assert len(world.events()) == 1


def test_a_refused_account_needs_attention_and_is_left_alone(world):
    connection = world.connect()
    world.poll(connection, 0)
    world.crm.error = ConnectorError("NEEDS_RECONNECT", "Reconnect")
    world.poll(connection, 5)
    assert run(world.store.get_connection(connection.scope, connection.id)).status == "needs_attention"
    world.crm.asked.clear()
    world.poll(connection, 6)
    assert world.crm.asked == []


def test_only_live_crm_accounts_of_products_that_take_events_are_looked_at(world):
    world.connect()  # replaced by the next sign-in of the same account
    newest = world.connect()
    other_customer = world.connect(reference="r2")
    world.connect(connector="slack")
    world.connect(product="quiet")
    gone = world.connect(label="gone")
    run(world.store.set_connection_status(gone.id, "disconnected"))
    for _ in range(2):  # a look still waiting is not queued again
        run(queue_polls(settings=world.settings, store=world.store, queue=world.queue))
    queued = sorted(job["payload"]["connection_id"] for job in world.queue._jobs.values())
    assert queued == sorted([newest.id, other_customer.id])


@pytest.mark.parametrize("kind, field", [("contact", "lastmodifieddate"), ("deal", "hs_lastmodifieddate")])
def test_hubspot_is_asked_for_the_window(kind, field):
    record = {**(CONTACT if kind == "contact" else DEAL), "createdAt": "2026-10-01T08:00:00.000Z",
              "updatedAt": "2026-11-03T09:30:00.000Z"}
    transport, requests = make({"results": [record], "paging": {"next": {"after": "50"}}})
    page = run(HubSpotCRM(transport=transport).list_changes(
        OAuthCredential("t"), kind, at(0), at(5), "10"
    ))
    sent = json.loads(requests[0].content)
    assert requests[0].url.path == f"/crm/v3/objects/{kind}s/search"
    assert sent["filterGroups"] == [{"filters": [
        {"propertyName": field, "operator": "GT", "value": str(int(at(0).timestamp() * 1000))},
        {"propertyName": field, "operator": "LTE", "value": str(int(at(5).timestamp() * 1000))},
    ]}]
    assert (sent["after"], page.next_page_token) == ("10", "50")
    [change] = page.items
    assert change.record.id == record["id"]
    assert (change.created_at, change.updated_at) == (
        datetime(2026, 10, 1, 8, tzinfo=timezone.utc), datetime(2026, 11, 3, 9, 30, tzinfo=timezone.utc))


@pytest.mark.parametrize("kind, table, row", [("contact", "Contact", CONTACT_ROW), ("deal", "Opportunity", DEAL_ROW)])
def test_salesforce_is_asked_for_the_window(kind, table, row):
    row = {**row, "CreatedDate": "2026-10-01T08:00:00.000+0000", "LastModifiedDate": "2026-11-03T09:30:00.000+0000"}
    transport, requests = make(rows(row))
    page = run(SalesforceCRM(transport=transport).list_changes(SF_CRED, kind, at(0), at(5)))
    asked = requests[0].url.params["q"]
    assert f"FROM {table} WHERE LastModifiedDate > 2026-12-07T10:00:00Z AND LastModifiedDate <= 2026-12-07T10:05:00Z" in asked
    assert "CreatedDate" in asked
    [change] = page.items
    assert change.record.id == row["Id"] and change.created_at.year == 2026
