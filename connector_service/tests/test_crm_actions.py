"""The five CRM actions in fake mode, for HubSpot and Salesforce (A11)."""

import pytest

from connector_service.tests.test_fake_actions import (
    HEADERS, assert_error, connect, data, make_client, run,
)

CRM = ["hubspot", "salesforce"]


@pytest.fixture
def client():
    return make_client()


@pytest.mark.parametrize("connector", CRM)
def test_the_catalog_lists_the_five_read_only_actions(client, connector):
    listed = {c["id"]: c for c in data(client.get("/v1/connectors", headers=HEADERS))["connectors"]}
    assert listed[connector]["type"] == "crm"
    assert [(a["name"], a["writes"]) for a in listed[connector]["actions"]] == [
        ("contact.list", False), ("contact.get", False), ("contact.search", False),
        ("company.list", False), ("deal.list", False),
    ]


@pytest.mark.parametrize("connector", CRM)
def test_contact_list_pages_without_repeating(client, connector):
    first = data(run(client, connector, "contact.list", {"limit": 2}))
    assert len(first["items"]) == 2 and first["next_page_token"]
    second = data(run(client, connector, "contact.list", {"limit": 2, "pageToken": first["next_page_token"]}))
    ids = [c["id"] for c in first["items"] + second["items"]]
    assert len(ids) == len(set(ids))
    assert {"id", "name", "email", "phone", "company_id", "updated_at"} == set(first["items"][0])


@pytest.mark.parametrize("connector", CRM)
def test_contact_get(client, connector):
    one = data(run(client, connector, "contact.get", {"contactId": "FAKE-CT1"}))
    assert one["id"] == "FAKE-CT1" and one["company_id"] == "FAKE-CO1"
    assert_error(run(client, connector, "contact.get", {"contactId": "nope"}), 404, "NOT_FOUND")


@pytest.mark.parametrize("connector", CRM)
def test_contact_search_by_email_and_name(client, connector):
    def found(payload):
        return [c["id"] for c in data(run(client, connector, "contact.search", payload))["items"]]

    assert found({"email": "PRIYA@example.com"}) == ["FAKE-CT1"]
    assert found({"name": "example"}) == ["FAKE-CT1", "FAKE-CT2", "FAKE-CT3"]
    assert found({"name": "kabir"}) == ["FAKE-CT2"]
    assert found({"email": "kabir@example.com", "name": "priya"}) == []
    assert found({"email": "nobody@example.com"}) == []


@pytest.mark.parametrize("connector", CRM)
def test_company_list(client, connector):
    page = data(run(client, connector, "company.list", {"limit": 1}))
    assert [c["id"] for c in page["items"]] == ["FAKE-CO1"] and page["next_page_token"]
    assert {"id", "name", "domain", "industry"} == set(page["items"][0])


@pytest.mark.parametrize("connector", CRM)
def test_deal_list_and_stage_filter(client, connector):
    everything = data(run(client, connector, "deal.list"))["items"]
    assert len(everything) == 3
    assert {"id", "name", "stage", "amount", "currency", "close_date", "contact_id", "company_id"} == set(everything[0])
    won = data(run(client, connector, "deal.list", {"stage": "closedwon"}))["items"]
    assert [d["id"] for d in won] == ["FAKE-D3"]


@pytest.mark.parametrize("connector", CRM)
def test_money_and_dates_are_sent_as_text(client, connector):
    deal = data(run(client, connector, "deal.list"))["items"][0]
    assert deal["amount"] == "12000.50" and deal["close_date"] == "2026-12-31"
    assert data(run(client, connector, "contact.list"))["items"][0]["updated_at"].startswith("2026-11-")


@pytest.mark.parametrize("connector", CRM)
@pytest.mark.parametrize(
    "action, payload",
    [
        ("contact.get", {}), ("contact.get", {"contactId": ""}), ("contact.get", {"contactId": 3}),
        ("contact.search", {}), ("contact.search", {"email": ""}), ("contact.search", {"name": 5}),
        ("contact.list", {"limit": 0}), ("contact.list", {"pageToken": "-1"}),
        ("company.list", {"limit": "x"}), ("deal.list", {"stage": 3}), ("deal.list", {"pageToken": "x"}),
    ],
)
def test_missing_or_bad_input_is_invalid(client, connector, action, payload):
    assert_error(run(client, connector, action, payload), 400, "INVALID_INPUT")


def test_crm_actions_do_not_exist_for_other_tools(client):
    assert_error(run(client, "slack", "contact.list"), 404, "NOT_FOUND")
    assert_error(run(client, "slack", "deal.list"), 404, "NOT_FOUND")


def test_there_is_no_crm_write_action(client):
    for action in ("contact.create", "contact.update", "deal.create", "deal.update"):
        assert_error(run(client, "hubspot", action, {}), 404, "NOT_FOUND")
