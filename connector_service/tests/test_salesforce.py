"""Salesforce sign-in and CRM reads against made-up Salesforce responses (A13).

The samples are written from memory of Salesforce's documentation, which could not
be fetched on 6 December. They are not recorded from a real org.
"""

import asyncio
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, unquote_plus, urlsplit

import httpx
import pytest

from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.tests.test_hubspot import form, make

run = asyncio.run
REDIRECT = "https://tunnel.example/v1/oauth/salesforce/callback"
INSTANCE = "https://acme.my.salesforce.com"
TOKEN = "00D-SECRET-session-token"
REFRESH = "5Aep-SECRET-refresh-token"
CRED = OAuthCredential(access_token=TOKEN, refresh_token=REFRESH, instance_url=INSTANCE)
CONTACT_ID, OTHER_ID = "003000000000001AAA", "003000000000002AAA"

TOKEN_REPLY = {
    "access_token": TOKEN, "refresh_token": REFRESH, "instance_url": INSTANCE,
    "id": "https://login.salesforce.com/id/00Dxx/005xx", "token_type": "Bearer",
    "issued_at": "1765000000000", "signature": "x", "scope": "api refresh_token",
}


def rows(*records, done=True):
    return {"totalSize": len(records), "done": done, "records": list(records)}


CONTACT_ROW = {
    "attributes": {"type": "Contact"}, "Id": CONTACT_ID, "Name": "Priya Example",
    "Email": "priya@example.com", "Phone": "+91 90000 00001", "AccountId": "001000000000001AAA",
    "LastModifiedDate": "2026-11-03T09:30:00.000+0000",
}
ACCOUNT_ROW = {
    "attributes": {"type": "Account"}, "Id": "001000000000001AAA", "Name": "Example Textiles",
    "Website": "https://www.example-textiles.example/about", "Industry": "Apparel",
}
DEAL_ROW = {
    "attributes": {"type": "Opportunity"}, "Id": "006000000000001AAA", "Name": "Renewal",
    "StageName": "Closed Won", "Amount": 12000.5, "CloseDate": "2026-12-31",
    "AccountId": "001000000000001AAA",
}


def oauth(transport):
    from connector_service.adapters.crm.salesforce_oauth import SalesforceOAuth

    return SalesforceOAuth("client-1", "s3cret-sf", transport=transport)


def crm(transport):
    from connector_service.adapters.crm.salesforce_crm import SalesforceCRM

    return SalesforceCRM(transport=transport)


def query_of(request):
    return parse_qs(request.url.query.decode())["q"][0]


# the allow list (plan 3.8)


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.my.salesforce.com", "https://acme.my.salesforce.com/",
        "https://acme--dev.sandbox.my.salesforce.com", "https://na1.salesforce.com",
        "https://acme.my.site.force.com", "https://ACME.My.Salesforce.COM",
        "https://acme.my.salesforce-setup.com",
    ],
)
def test_salesforce_addresses_are_accepted(url):
    from connector_service.adapters.crm.salesforce_api import checked_instance_url

    assert checked_instance_url(url).startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "http://acme.my.salesforce.com", "https://localhost", "https://127.0.0.1",
        "https://10.0.0.5", "https://192.168.1.1", "https://169.254.169.254",
        "https://[::1]", "https://evil.example", "https://salesforce.com.evil.example",
        "https://evilsalesforce.com", "https://salesforce.com", "https://my.salesforce.com.",
        "https://acme.my.salesforce.com@evil.example", "https://evil.example@acme.my.salesforce.com",
        "https://evil.example#.salesforce.com", "https://evil.example?.salesforce.com",
        "https://evil.example\\@acme.my.salesforce.com", "https://acme.my.salesforce.com:8443",
        "https://acme.my.salesforce.com/x/../y", "https://acme.my.salesforce.com?x=1",
        "https://acme.my.salesforce.com\n", " https://acme.my.salesforce.com",
        "ftp://acme.my.salesforce.com", "//acme.my.salesforce.com", "", None, 5,
    ],
)
def test_other_addresses_are_refused(url):
    from connector_service.adapters.crm.salesforce_api import checked_instance_url

    with pytest.raises(ConnectorError) as caught:
        checked_instance_url(url)
    assert caught.value.code == "PROVIDER_ERROR"
    assert "evil" not in caught.value.message


# escaping


def test_escaping_covers_every_reserved_character():
    from connector_service.adapters.crm.salesforce_api import soql_string

    assert soql_string("a'b") == "'a\\'b'"
    assert soql_string('a"b\\c') == "'a\\\"b\\\\c'"
    assert soql_string("a\nb\rc\td\be\ff") == "'a\\nb\\rc\\td\\be\\ff'"
    assert soql_string("50%_") == "'50%_'"


def test_like_escaping_also_covers_percent_and_underscore():
    from connector_service.adapters.crm.salesforce_api import soql_like

    assert soql_like("50%_x") == "'%50\\%\\_x%'"


@pytest.mark.parametrize("bad", ["a\x00b", "a\x1fb", "a\x7fb"])
def test_other_control_characters_are_refused(bad):
    from connector_service.adapters.crm.salesforce_api import soql_string

    with pytest.raises(ConnectorError) as caught:
        soql_string(bad)
    assert caught.value.code == "INVALID_INPUT"


def outside_quotes(query):
    """The query with every quoted string removed, reading backslash escapes as Salesforce does."""
    kept, i, open_quote = "", 0, False
    while i < len(query):
        char = query[i]
        if open_quote and char == "\\":
            i += 2
            continue
        if char == "'":
            open_quote = not open_quote
            kept += "§" if open_quote else ""
        elif not open_quote:
            kept += char
        i += 1
    assert not open_quote, "a quote was left open"
    return kept


@pytest.mark.parametrize(
    "term",
    ["x' OR Name != '", "x\\' OR Name != \\'", "\\", "'", "x'; DELETE", "%' OR '1'='1", "a\\\\'"],
)
def test_a_search_term_cannot_change_the_query(term):
    transport, requests = make(rows())
    skeleton = None
    for kind in ("email", "name"):
        run(crm(transport).search_contacts(CRED, **{kind: term}))
        sent = outside_quotes(query_of(requests[-1]))
        assert term not in sent
        field = "Email" if kind == "email" else "Name"
        sent_without_literal = sent
        assert sent_without_literal.count("§") == 1  # one literal, nothing else opened
        assert f"{field} " in sent_without_literal
        skeleton = sent_without_literal
    assert "OR" not in skeleton.replace("ORDER", "") and "DELETE" not in skeleton


def test_a_stage_filter_cannot_change_the_query():
    transport, requests = make(rows())
    run(crm(transport).list_deals(CRED, stage="x' OR Amount > 0 OR StageName = '"))
    assert "OR" not in outside_quotes(query_of(requests[0])).replace("ORDER", "")


# sign-in


def test_authorization_url_uses_pkce_and_asks_for_api_and_refresh_token():
    adapter = oauth(make({})[0])
    url = urlsplit(adapter.authorization_url("the-state", REDIRECT, "challenge-1"))
    assert (url.scheme, url.netloc, url.path) == ("https", "login.salesforce.com", "/services/oauth2/authorize")
    query = {n: v[0] for n, v in parse_qs(url.query).items()}
    assert query == {
        "response_type": "code", "client_id": "client-1", "redirect_uri": REDIRECT,
        "scope": "api refresh_token", "state": "the-state",
        "code_challenge": "challenge-1", "code_challenge_method": "S256",
    }
    assert adapter.uses_pkce is True


def test_exchange_sends_the_verifier_and_returns_instance_url_and_label():
    transport, requests = make(TOKEN_REPLY)
    before = datetime.now(timezone.utc)
    credential, label = run(oauth(transport).exchange_code("the-code", REDIRECT, "verifier-1"))
    assert (credential.access_token, credential.refresh_token) == (TOKEN, REFRESH)
    assert credential.instance_url == INSTANCE and label == "acme.my.salesforce.com"
    assert credential.scopes == ("api", "refresh_token")
    # Salesforce gives no expiry, so a short one is assumed and the token is renewed early.
    assert timedelta(minutes=5) < credential.expires_at - before <= timedelta(minutes=15, seconds=5)
    request = requests[0]
    assert (request.method, str(request.url)) == ("POST", "https://login.salesforce.com/services/oauth2/token")
    assert form(request) == {
        "grant_type": "authorization_code", "code": "the-code", "redirect_uri": REDIRECT,
        "client_id": "client-1", "client_secret": "s3cret-sf", "code_verifier": "verifier-1",
    }


@pytest.mark.parametrize("bad", ["http://acme.my.salesforce.com", "https://evil.example", "https://127.0.0.1", None])
def test_a_token_reply_pointing_somewhere_else_is_refused(bad):
    transport, requests = make({**TOKEN_REPLY, "instance_url": bad})
    with pytest.raises(ConnectorError) as caught:
        run(oauth(transport).exchange_code("c", REDIRECT, "v"))
    assert caught.value.code == "PROVIDER_ERROR" and "evil" not in caught.value.message
    assert len(requests) == 1


def test_refresh_sends_the_refresh_token_and_keeps_what_was_not_returned():
    reply = {"access_token": "00D-new", "instance_url": INSTANCE, "token_type": "Bearer", "scope": "api"}
    transport, requests = make(reply)
    new = run(oauth(transport).refresh(CRED))
    assert new.access_token == "00D-new" and new.refresh_token == REFRESH
    assert new.instance_url == INSTANCE and new.expires_at > datetime.now(timezone.utc)
    assert form(requests[0]) == {
        "grant_type": "refresh_token", "refresh_token": REFRESH,
        "client_id": "client-1", "client_secret": "s3cret-sf",
    }


def test_a_refresh_that_moves_the_org_updates_the_instance_address():
    moved = "https://acme.my.salesforce-setup.com"
    new = run(oauth(make({"access_token": "00D-new", "instance_url": moved})[0]).refresh(CRED))
    assert new.instance_url == moved


def test_a_refresh_without_an_address_keeps_the_old_one_and_a_bad_one_is_refused():
    new = run(oauth(make({"access_token": "00D-new"})[0]).refresh(CRED))
    assert new.instance_url == INSTANCE
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make({"access_token": "00D-new", "instance_url": "https://evil.example"})[0]).refresh(CRED))
    assert caught.value.code == "PROVIDER_ERROR"


@pytest.mark.parametrize(
    "status, body, code",
    [
        (400, {"error": "invalid_grant", "error_description": "SECRET expired access/refresh token"}, "NEEDS_RECONNECT"),
        (401, {"error": "SECRET"}, "NEEDS_RECONNECT"),
        (429, "SECRET", "RATE_LIMITED"),
        (503, "SECRET", "PROVIDER_ERROR"),
        (200, "SECRET not json", "PROVIDER_ERROR"),
        (200, {"instance_url": INSTANCE, "SECRET": 1}, "PROVIDER_ERROR"),
    ],
)
def test_refresh_failures_map_without_the_vendor_body(status, body, code):
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make(body, status)[0]).refresh(CRED))
    assert caught.value.code == code and "SECRET" not in caught.value.message


def test_a_bad_code_is_invalid_input_and_bad_app_settings_are_ours_to_fix():
    for error, code in [("invalid_grant", "INVALID_INPUT"), ("invalid_client_id", "INTERNAL_ERROR"),
                        ("redirect_uri_mismatch", "INTERNAL_ERROR"), ("invalid_client", "INTERNAL_ERROR")]:
        with pytest.raises(ConnectorError) as caught:
            run(oauth(make({"error": error, "error_description": "SECRET"}, 400)[0]).exchange_code("c", REDIRECT, "v"))
        assert caught.value.code == code and "SECRET" not in caught.value.message


def test_a_network_failure_is_a_retryable_provider_error():
    with pytest.raises(ConnectorError) as caught:
        run(oauth(make(httpx.ConnectError("SECRET host"))[0]).refresh(CRED))
    assert (caught.value.code, caught.value.retryable) == ("PROVIDER_ERROR", True)


def test_revoke_posts_the_refresh_token_and_tolerates_one_already_dead():
    transport, requests = make("", 200)
    run(oauth(transport).revoke(CRED))
    assert (requests[0].method, str(requests[0].url)) == ("POST", "https://login.salesforce.com/services/oauth2/revoke")
    assert form(requests[0]) == {"token": REFRESH}
    run(oauth(make({"error": "unsupported_token_type"}, 400)[0]).revoke(CRED))  # no error
    with pytest.raises(ConnectorError):
        run(oauth(make("", 500)[0]).revoke(CRED))
    only = make("", 200)
    run(oauth(only[0]).revoke(OAuthCredential(access_token="only-access")))
    assert form(only[1][0]) == {"token": "only-access"}


def test_the_client_settings_must_be_given():
    from connector_service.adapters.crm.salesforce_oauth import SalesforceOAuth

    with pytest.raises(ConnectorError):
        SalesforceOAuth("", "x")


# reading


def test_list_contacts_calls_the_instance_with_a_query_and_converts():
    transport, requests = make(rows(CONTACT_ROW))
    page = run(crm(transport).list_contacts(CRED, None, 25))
    [contact] = page.items
    assert (contact.id, contact.name, contact.email, contact.phone, contact.company_id) == (
        CONTACT_ID, "Priya Example", "priya@example.com", "+91 90000 00001", "001000000000001AAA")
    assert contact.updated_at == datetime(2026, 11, 3, 9, 30, tzinfo=timezone.utc)
    assert page.next_page_token is None
    request = requests[0]
    assert (request.method, request.url.host, request.url.path) == (
        "GET", "acme.my.salesforce.com", "/services/data/v62.0/query")
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert query_of(request) == (
        "SELECT Id, Name, Email, Phone, AccountId, LastModifiedDate FROM Contact ORDER BY Id LIMIT 26")


def test_a_full_page_gives_a_token_that_continues_after_its_last_record():
    second = {**CONTACT_ROW, "Id": OTHER_ID}
    third = {**CONTACT_ROW, "Id": "003000000000003AAA"}
    transport, requests = make(rows(CONTACT_ROW, second, third))
    page = run(crm(transport).list_contacts(CRED, None, 2))
    assert [c.id for c in page.items] == [CONTACT_ID, OTHER_ID] and page.next_page_token == OTHER_ID
    run(crm(transport).list_contacts(CRED, OTHER_ID, 2))
    assert f"WHERE Id > '{OTHER_ID}'" in query_of(requests[1])


@pytest.mark.parametrize("token", ["x' OR '1'='1", "../../x", "abc", "0" * 19, "00300000000000 1", "003000000000001AA'"])
def test_a_page_token_that_is_not_an_id_is_refused_without_a_call(token):
    transport, requests = make(rows())
    with pytest.raises(ConnectorError) as caught:
        run(crm(transport).list_contacts(CRED, token))
    assert caught.value.code == "INVALID_INPUT" and requests == []


def test_limit_is_capped():
    transport, requests = make(rows())
    run(crm(transport).list_contacts(CRED, None, 1000))
    assert query_of(requests[0]).endswith("LIMIT 201")


def test_get_contact_by_id_and_a_missing_or_malformed_one():
    transport, requests = make(rows(CONTACT_ROW))
    assert run(crm(transport).get_contact(CRED, CONTACT_ID)).id == CONTACT_ID
    assert f"WHERE Id = '{CONTACT_ID}'" in query_of(requests[0])
    with pytest.raises(ConnectorError) as caught:
        run(crm(make(rows())[0]).get_contact(CRED, CONTACT_ID))
    assert caught.value.code == "NOT_FOUND"
    transport, requests = make(rows(CONTACT_ROW))
    for bad in ("x' OR Id != '", "../x", ""):
        with pytest.raises(ConnectorError) as caught:
            run(crm(transport).get_contact(CRED, bad))
        assert caught.value.code == "NOT_FOUND"
    assert requests == []


def test_search_by_email_and_name():
    transport, requests = make(rows(CONTACT_ROW))
    run(crm(transport).search_contacts(CRED, email="Priya@Example.com", name="priya"))
    assert query_of(requests[0]) == (
        "SELECT Id, Name, Email, Phone, AccountId, LastModifiedDate FROM Contact "
        "WHERE Email = 'Priya@Example.com' AND Name LIKE '%priya%' ORDER BY Id LIMIT 51")


def test_search_pages_after_the_last_id():
    transport, requests = make(rows())
    run(crm(transport).search_contacts(CRED, email="a@b.co", page_token=CONTACT_ID))
    assert f"AND Id > '{CONTACT_ID}'" in query_of(requests[0])


def test_companies_convert_the_website_to_a_domain():
    page = run(crm(make(rows(ACCOUNT_ROW))[0]).list_companies(CRED))
    assert [(c.id, c.name, c.domain, c.industry) for c in page.items] == [
        ("001000000000001AAA", "Example Textiles", "example-textiles.example", "Apparel")]


def test_deals_convert_with_money_and_dates():
    transport, requests = make(rows(DEAL_ROW))
    [deal] = run(crm(transport).list_deals(CRED)).items
    assert (deal.id, deal.name, deal.stage, deal.amount) == ("006000000000001AAA", "Renewal", "Closed Won", Decimal("12000.5"))
    assert (deal.close_date, deal.company_id, deal.contact_id, deal.currency) == (
        date(2026, 12, 31), "001000000000001AAA", None, None)
    assert "FROM Opportunity ORDER BY Id" in query_of(requests[0])


def test_deal_stage_filter_is_a_quoted_value():
    transport, requests = make(rows())
    run(crm(transport).list_deals(CRED, stage="Closed Won"))
    assert "WHERE StageName = 'Closed Won'" in query_of(requests[0])


def test_a_deal_with_no_amount_converts():
    bare = {**DEAL_ROW, "Amount": None, "CloseDate": None, "AccountId": None}
    [deal] = run(crm(make(rows(bare))[0]).list_deals(CRED)).items
    assert (deal.amount, deal.close_date, deal.company_id) == (None, None, None)


@pytest.mark.parametrize(
    "status, body, code, retryable",
    [
        (401, [{"message": "SECRET", "errorCode": "INVALID_SESSION_ID"}], "NEEDS_RECONNECT", False),
        (403, [{"message": "SECRET", "errorCode": "INSUFFICIENT_ACCESS"}], "FORBIDDEN", False),
        (403, [{"message": "SECRET", "errorCode": "REQUEST_LIMIT_EXCEEDED"}], "RATE_LIMITED", True),
        (404, [{"message": "SECRET", "errorCode": "NOT_FOUND"}], "NOT_FOUND", False),
        (400, [{"message": "SECRET", "errorCode": "MALFORMED_QUERY"}], "PROVIDER_ERROR", False),
        (500, "SECRET", "PROVIDER_ERROR", True),
        (503, "SECRET", "PROVIDER_ERROR", True),
        (418, "SECRET", "PROVIDER_ERROR", False),
    ],
)
def test_vendor_failures_become_our_errors_without_the_vendor_body(status, body, code, retryable):
    with pytest.raises(ConnectorError) as caught:
        run(crm(make(body, status)[0]).list_companies(CRED))
    assert (caught.value.code, caught.value.retryable) == (code, retryable)
    assert "SECRET" not in caught.value.message


def test_unreadable_answers_and_network_failures_are_provider_errors():
    for reply in ("SECRET <html>", [1, 2], {"records": "SECRET"}, {"SECRET": 1}, httpx.ReadTimeout("SECRET")):
        with pytest.raises(ConnectorError) as caught:
            run(crm(make(reply)[0]).list_contacts(CRED))
        assert caught.value.code == "PROVIDER_ERROR" and "SECRET" not in caught.value.message


def test_redirects_are_not_followed():
    transport, requests = make(lambda r: httpx.Response(302, headers={"location": "https://evil.example/"}))
    with pytest.raises(ConnectorError):
        run(crm(transport).list_contacts(CRED))
    assert len(requests) == 1


@pytest.mark.parametrize("url", ["http://acme.my.salesforce.com", "https://169.254.169.254", "https://evil.example", None])
def test_a_stored_address_that_fails_the_check_is_never_called(url):
    transport, requests = make(rows())
    bad = OAuthCredential(access_token=TOKEN, instance_url=url)
    with pytest.raises(ConnectorError) as caught:
        run(crm(transport).list_contacts(bad))
    assert requests == [] and TOKEN not in caught.value.message
    assert caught.value.code in ("NEEDS_RECONNECT", "PROVIDER_ERROR")


def test_a_fake_connection_credential_is_refused():
    with pytest.raises(ConnectorError) as caught:
        run(crm(make({})[0]).list_contacts(KeyCredential({"k": "v"})))
    assert caught.value.code == "NEEDS_RECONNECT"
