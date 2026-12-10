"""HubSpot sign-in and CRM reads against made-up HubSpot responses (A12).

The samples are written from HubSpot's documentation (read 6 December), not
recorded from a real account. They must be replaced by recorded ones when the
real contact is read.
"""

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.core.crm import Contact
from connector_service.core.errors import ConnectorError

run = asyncio.run
REDIRECT = "https://tunnel.example/v1/oauth/hubspot/callback"
TOKEN = "pat-na1-SECRET-access-token"
REFRESH = "na1-SECRET-refresh-token"
CRED = OAuthCredential(access_token=TOKEN, refresh_token=REFRESH)

TOKEN_REPLY = {
    "token_type": "bearer", "access_token": TOKEN, "refresh_token": REFRESH,
    "expires_in": 1800, "hub_id": 12345,
    "scopes": ["crm.objects.contacts.read", "crm.objects.companies.read", "crm.objects.deals.read", "oauth"],
}
INTROSPECT_REPLY = {"active": True, "hub_id": 12345, "hub_domain": "acme-test.example", "user": "a@b.c"}
CONTACT = {
    "id": "501", "createdAt": "2026-10-01T08:00:00.000Z", "updatedAt": "2026-11-03T09:30:00.000Z",
    "properties": {
        "firstname": "Priya", "lastname": "Example", "email": "priya@example.com",
        "phone": "+91 90000 00001", "associatedcompanyid": "9001",
        "lastmodifieddate": "2026-11-03T09:30:00.000Z",
    },
}
COMPANY = {
    "id": "9001", "updatedAt": "2026-11-01T00:00:00.000Z",
    "properties": {"name": "Example Textiles", "domain": "example-textiles.example", "industry": "TEXTILES"},
}
DEAL = {
    "id": "7001", "updatedAt": "2026-11-01T00:00:00.000Z",
    "properties": {
        "dealname": "Renewal", "dealstage": "closedwon", "amount": "12000.50",
        "closedate": "2026-12-31T00:00:00.000Z", "deal_currency_code": "INR",
    },
    "associations": {
        "contacts": {"results": [{"id": "501", "type": "deal_to_contact"}]},
        "companies": {"results": [{"id": "9001", "type": "deal_to_company"}]},
    },
}


def form(request):
    return {n: v[0] for n, v in parse_qs(request.content.decode()).items()}


def make(reply, status=200, headers=None):
    """A stand-in HubSpot that records requests. `reply` may be a function of the request."""
    requests = []

    def handle(request):
        requests.append(request)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return reply(request)
        if isinstance(reply, str):
            return httpx.Response(status, text=reply, headers=headers)
        return httpx.Response(status, json=reply, headers=headers)

    return httpx.MockTransport(handle), requests


def oauth(transport):
    from connector_service.adapters.crm.hubspot_oauth import HubSpotOAuth

    return HubSpotOAuth("client-1", "s3cret-hubspot", transport=transport)


def crm(transport):
    from connector_service.adapters.crm.hubspot_crm import HubSpotCRM

    return HubSpotCRM(transport=transport)


# sign-in


def test_authorization_url_asks_for_the_read_scopes_and_oauth():
    adapter = oauth(make({})[0])
    url = urlsplit(adapter.authorization_url("the-state", REDIRECT, None))
    assert (url.scheme, url.netloc, url.path) == ("https", "app.hubspot.com", "/oauth/authorize")
    query = {n: v[0] for n, v in parse_qs(url.query).items()}
    assert query == {
        "client_id": "client-1", "redirect_uri": REDIRECT, "state": "the-state",
        "scope": "crm.objects.contacts.read crm.objects.companies.read crm.objects.deals.read oauth",
    }
    assert adapter.uses_pkce is False


def test_exchange_returns_the_credential_with_an_expiry_and_the_account_domain():
    def reply(request):
        if request.url.path == "/oauth/v3/token":
            return httpx.Response(200, json=TOKEN_REPLY)
        return httpx.Response(200, json=INTROSPECT_REPLY)

    transport, requests = make(reply)
    before = datetime.now(timezone.utc)
    credential, label = run(oauth(transport).exchange_code("the-code", REDIRECT, None))
    assert credential.access_token == TOKEN and credential.refresh_token == REFRESH
    assert timedelta(minutes=29) < credential.expires_at - before <= timedelta(minutes=31)
    assert "crm.objects.deals.read" in credential.scopes
    assert label == "acme-test.example"
    first = requests[0]
    assert (first.method, str(first.url)) == ("POST", "https://api.hubspot.com/oauth/v3/token")
    assert first.headers["content-type"] == "application/x-www-form-urlencoded"
    assert form(first) == {
        "grant_type": "authorization_code", "code": "the-code", "redirect_uri": REDIRECT,
        "client_id": "client-1", "client_secret": "s3cret-hubspot",
    }


def test_a_failed_account_lookup_does_not_fail_the_connect():
    transport, _ = make(lambda r: httpx.Response(200, json=TOKEN_REPLY) if r.url.path.endswith("/token") else httpx.Response(500))
    _, label = run(oauth(transport).exchange_code("c", REDIRECT, None))
    assert label == "HubSpot account 12345"


def test_refresh_sends_the_refresh_token_and_moves_the_expiry():
    transport, requests = make({**TOKEN_REPLY, "access_token": "pat-new"})
    before = datetime.now(timezone.utc)
    new = run(oauth(transport).refresh(CRED))
    assert new.access_token == "pat-new" and new.expires_at > before + timedelta(minutes=29)
    assert form(requests[0]) == {
        "grant_type": "refresh_token", "refresh_token": REFRESH,
        "client_id": "client-1", "client_secret": "s3cret-hubspot",
    }


def test_refresh_keeps_the_old_refresh_token_if_none_comes_back():
    reply = {k: v for k, v in TOKEN_REPLY.items() if k != "refresh_token"}
    new = run(oauth(make(reply)[0]).refresh(CRED))
    assert new.refresh_token == REFRESH


@pytest.mark.parametrize(
    "status, body, code",
    [
        (400, {"status": "BAD_REFRESH_TOKEN", "error": "invalid_grant", "message": "SECRET-body"}, "NEEDS_RECONNECT"),
        (401, {"message": "SECRET-body"}, "NEEDS_RECONNECT"),
        (429, {"message": "SECRET-body", "errorType": "RATE_LIMIT"}, "RATE_LIMITED"),
        (503, "SECRET-body", "PROVIDER_ERROR"),
        (200, "SECRET not json", "PROVIDER_ERROR"),
        (200, {"no": "token SECRET"}, "PROVIDER_ERROR"),
    ],
)
def test_refresh_failures_map_without_the_vendor_body(status, body, code):
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make(body, status)[0]).refresh(CRED))
    assert caught.value.code == code
    assert "SECRET" not in caught.value.message


def test_a_bad_code_is_invalid_input_and_bad_app_settings_are_ours_to_fix():
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make({"error": "invalid_grant", "message": "SECRET"}, 400)[0]).exchange_code("c", REDIRECT, None))
    assert caught.value.code == "INVALID_INPUT"
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make({"error": "invalid_client", "message": "SECRET"}, 401)[0]).exchange_code("c", REDIRECT, None))
    assert caught.value.code == "INTERNAL_ERROR"


def test_a_network_failure_is_a_retryable_provider_error():
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make(httpx.ConnectError("SECRET host"))[0]).refresh(CRED))
    assert (caught.value.code, caught.value.retryable) == ("PROVIDER_ERROR", True)
    assert "SECRET" not in caught.value.message


def test_revoke_deletes_the_refresh_token_and_tolerates_one_already_dead():
    transport, requests = make("", 204)
    run(oauth(transport).revoke(CRED))
    assert (requests[0].method, requests[0].url.host, requests[0].url.path) == (
        "DELETE", "api.hubapi.com", f"/oauth/v1/refresh-tokens/{REFRESH}",
    )
    run(oauth(make("", 404)[0]).revoke(CRED))  # no error
    with pytest.raises(ConnectorError):
        run(oauth(make("", 500)[0]).revoke(CRED))
    run(oauth(make("", 204)[0]).revoke(OAuthCredential(access_token="only-access")))  # nothing to revoke


def test_the_client_settings_must_be_given():
    from connector_service.adapters.crm.hubspot_oauth import HubSpotOAuth

    with pytest.raises(ConnectorError):
        HubSpotOAuth("", "x")


# reading


def test_list_contacts_asks_for_the_fields_and_converts_them():
    transport, requests = make({"results": [CONTACT], "paging": {"next": {"after": "502"}}})
    page = run(crm(transport).list_contacts(CRED, "500", 25))
    assert page.items == [
        Contact("501", "Priya Example", "priya@example.com", "+91 90000 00001", "9001",
                datetime(2026, 11, 3, 9, 30, tzinfo=timezone.utc))
    ]
    assert page.next_page_token == "502"
    request = requests[0]
    assert (request.method, request.url.host, request.url.path) == ("GET", "api.hubapi.com", "/crm/v3/objects/contacts")
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    query = {n: v[0] for n, v in parse_qs(request.url.query.decode()).items()}
    assert query["limit"] == "25" and query["after"] == "500"
    assert "associatedcompanyid" in query["properties"].split(",")


def test_the_last_page_has_no_token_and_a_nameless_contact_gets_a_blank_name():
    bare = {"id": "9", "properties": {"email": "x@y.z"}}
    page = run(crm(make({"results": [bare]})[0]).list_contacts(CRED))
    assert page.next_page_token is None
    assert (page.items[0].name, page.items[0].email, page.items[0].updated_at) == ("", "x@y.z", None)


def test_limit_is_capped_at_what_hubspot_allows():
    transport, requests = make({"results": []})
    run(crm(transport).list_contacts(CRED, None, 1000))
    assert requests[0].url.params["limit"] == "100"


def test_get_contact_and_a_missing_one():
    transport, requests = make(CONTACT)
    assert run(crm(transport).get_contact(CRED, "501")).id == "501"
    assert requests[0].url.path == "/crm/v3/objects/contacts/501"
    with pytest.raises(ConnectorError) as caught:
        run(crm(make({"message": "SECRET"}, 404)[0]).get_contact(CRED, "nope"))
    assert caught.value.code == "NOT_FOUND"


@pytest.mark.parametrize("bad_id", ["501/../../x", "5 01", "a?b=c", "..", "https://evil.example/x"])
def test_a_contact_id_cannot_change_the_path(bad_id):
    transport, requests = make(CONTACT)
    with pytest.raises(ConnectorError) as caught:
        run(crm(transport).get_contact(CRED, bad_id))
    assert caught.value.code == "NOT_FOUND" and requests == []


def body_of(request):
    return json.loads(request.content)


def test_search_by_email_is_one_exact_filter():
    transport, requests = make({"results": [CONTACT]})
    run(crm(transport).search_contacts(CRED, email="Priya@Example.com"))
    request = requests[0]
    assert (request.method, request.url.path) == ("POST", "/crm/v3/objects/contacts/search")
    assert body_of(request)["filterGroups"] == [
        {"filters": [{"propertyName": "email", "operator": "EQ", "value": "Priya@Example.com"}]}
    ]


def test_search_by_one_word_checks_first_or_last_name():
    transport, requests = make({"results": []})
    run(crm(transport).search_contacts(CRED, name="priya"))
    groups = body_of(requests[0])["filterGroups"]
    assert [g["filters"][0]["propertyName"] for g in groups] == ["firstname", "lastname"]
    assert all(g["filters"][0]["operator"] == "CONTAINS_TOKEN" for g in groups)


def test_search_by_two_words_and_email_all_must_match():
    transport, requests = make({"results": []})
    run(crm(transport).search_contacts(CRED, email="p@x.co", name="Priya Example", page_token="20"))
    sent = body_of(requests[0])
    [group] = sent["filterGroups"]
    assert {(f["propertyName"], f["operator"]) for f in group["filters"]} == {
        ("email", "EQ"), ("firstname", "CONTAINS_TOKEN"), ("lastname", "CONTAINS_TOKEN"),
    }
    assert sent["after"] == "20"


def test_search_input_is_only_ever_a_json_value():
    transport, requests = make({"results": []})
    nasty = 'x"}],"limit":1000000,"y":*'
    run(crm(transport).search_contacts(CRED, name=nasty))
    sent = body_of(requests[0])
    assert set(sent) <= {"filterGroups", "properties", "limit", "after"}
    assert len(sent["filterGroups"]) == 2  # still firstname OR lastname, nothing more


def test_companies_convert():
    page = run(crm(make({"results": [COMPANY]})[0]).list_companies(CRED))
    assert [(c.id, c.name, c.domain, c.industry) for c in page.items] == [
        ("9001", "Example Textiles", "example-textiles.example", "TEXTILES")
    ]


def test_deals_convert_with_money_dates_and_associations():
    transport, requests = make({"results": [DEAL]})
    page = run(crm(transport).list_deals(CRED))
    [deal] = page.items
    assert (deal.id, deal.name, deal.stage, deal.amount, deal.currency) == (
        "7001", "Renewal", "closedwon", Decimal("12000.50"), "INR")
    assert (deal.close_date, deal.contact_id, deal.company_id) == (date(2026, 12, 31), "501", "9001")
    assert requests[0].url.params["associations"] == "contacts,companies"
    assert requests[0].method == "GET"


def test_a_deal_without_amount_or_associations_still_converts():
    bare = {"id": "1", "properties": {"dealname": "x", "amount": ""}}
    [deal] = run(crm(make({"results": [bare]})[0]).list_deals(CRED)).items
    assert (deal.amount, deal.close_date, deal.contact_id, deal.company_id, deal.currency) == (None,) * 5


def test_deal_stage_filter_goes_through_search():
    transport, requests = make({"results": [DEAL]})
    run(crm(transport).list_deals(CRED, stage="closedwon", page_token="3"))
    request = requests[0]
    assert (request.method, request.url.path) == ("POST", "/crm/v3/objects/deals/search")
    sent = body_of(request)
    assert sent["filterGroups"] == [{"filters": [{"propertyName": "dealstage", "operator": "EQ", "value": "closedwon"}]}]
    assert sent["after"] == "3"


def test_a_deal_amount_that_is_not_a_number_is_a_provider_error():
    bad = {"id": "1", "properties": {"dealname": "x", "amount": "SECRET-twelve"}}
    with pytest.raises(ConnectorError) as caught:
        run(crm(make({"results": [bad]})[0]).list_deals(CRED))
    assert caught.value.code == "PROVIDER_ERROR" and "SECRET" not in caught.value.message


@pytest.mark.parametrize(
    "status, headers, code, retryable",
    [
        (401, None, "NEEDS_RECONNECT", False),
        (403, None, "FORBIDDEN", False),
        (404, None, "NOT_FOUND", False),
        (400, None, "INVALID_INPUT", False),
        (429, {"retry-after": "3"}, "RATE_LIMITED", True),
        (500, None, "PROVIDER_ERROR", True),
        (502, None, "PROVIDER_ERROR", True),
        (418, None, "PROVIDER_ERROR", False),
    ],
)
def test_vendor_failures_become_our_errors_without_the_vendor_body(status, headers, code, retryable):
    transport, _ = make({"message": "SECRET vendor text", "correlationId": "SECRET"}, status, headers)
    with pytest.raises(ConnectorError) as caught:
        run(crm(transport).list_companies(CRED))
    assert (caught.value.code, caught.value.retryable) == (code, retryable)
    assert "SECRET" not in caught.value.message


def test_unreadable_answers_and_network_failures_are_provider_errors():
    for reply in ("SECRET <html>", [1, 2], {"results": "SECRET"}, httpx.ReadTimeout("SECRET")):
        with pytest.raises(ConnectorError) as caught:
            run(crm(make(reply)[0]).list_contacts(CRED))
        assert caught.value.code == "PROVIDER_ERROR" and "SECRET" not in caught.value.message


def test_redirects_are_not_followed():
    transport, requests = make(lambda r: httpx.Response(302, headers={"location": "https://evil.example/"}))
    with pytest.raises(ConnectorError):
        run(crm(transport).list_contacts(CRED))
    assert len(requests) == 1


def test_a_fake_connection_credential_is_refused():
    with pytest.raises(ConnectorError) as caught:
        run(crm(make({})[0]).list_contacts(KeyCredential({"k": "v"})))
    assert caught.value.code == "NEEDS_RECONNECT"
