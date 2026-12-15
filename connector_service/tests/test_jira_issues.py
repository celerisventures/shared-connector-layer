"""Reading and writing Jira, against a stand-in."""

import asyncio
import json

import httpx
import pytest

from connector_service.adapters.issues.adf import from_adf, to_adf
from connector_service.adapters.issues.jira_issues import JiraIssues
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
BASE = "https://api.atlassian.com/ex/jira/cloud-1"
API = "/ex/jira/cloud-1/rest/api/3"
ME = OAuthCredential("token-1", instance_url=BASE, account_id="cloud-1")


def jira(*replies, seen=None):
    """Answers in order. A reply is (status, body) or an exception."""
    queue = list(replies)

    def handle(request):
        if seen is not None:
            seen.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply[0], reply[1]
        headers = reply[2] if len(reply) > 2 else {}
        if body is None:
            return httpx.Response(status, headers=headers)
        return httpx.Response(status, json=body, headers=headers)

    return JiraIssues(transport=httpx.MockTransport(handle))


def raw_issue(**fields):
    base = {
        "summary": "Broken", "status": {"name": "To Do"}, "issuetype": {"name": "Bug"},
        "project": {"key": "SUP"}, "assignee": None, "priority": None, "labels": [],
        "description": None, "created": "2026-12-01T09:00:00.000+0530",
        "updated": "2026-12-02T09:00:00.000+0000",
    }
    return {"id": "10012", "key": "SUP-12", "fields": {**base, **fields}}


# plain text <-> Atlassian's document format


def test_plain_text_survives_a_round_trip():
    assert from_adf(to_adf("one\ntwo\n\nthree")) == "one\ntwo\n\nthree"


def test_rich_content_reads_as_text():
    def p(*nodes):
        return {"type": "paragraph", "content": list(nodes)}

    def t(text):
        return {"type": "text", "text": text}

    doc = {"type": "doc", "content": [
        p(t("hi "), {"type": "mention", "attrs": {"text": "@Asha"}}),
        {"type": "bulletList", "content": [
            {"type": "listItem", "content": [p(t("first"))]},
            {"type": "listItem", "content": [p(t("second"))]},
        ]},
        {"type": "table", "content": [{"type": "tableRow", "content": [
            {"type": "tableCell", "content": [p(t("a"))]},
            {"type": "tableCell", "content": [p(t("b"))]},
        ]}]},
        {"type": "codeBlock", "content": [t("x = 1")]},
        {"type": "panel", "content": [p(t("in a panel"))]},
    ]}
    assert from_adf(doc) == "hi @Asha\n- first\n- second\na\tb\nx = 1\nin a panel"


@pytest.mark.parametrize("node", [None, {}, {"type": "doc", "content": []}])
def test_an_empty_document_is_none(node):
    assert from_adf(node) is None


# reads


def test_an_issue_with_empty_fields():
    issue = run(jira((200, raw_issue())).get_issue(ME, "SUP-12"))
    assert (issue.key, issue.project_key, issue.status, issue.issue_type) == (
        "SUP-12", "SUP", "To Do", "Bug")
    assert (issue.assignee_id, issue.priority, issue.description, issue.labels) == (
        None, None, None, [])
    assert issue.created_at.utcoffset().total_seconds() == 19800


def test_search_uses_the_new_endpoint_and_passes_the_page_token_both_ways():
    seen = []
    reply = {"issues": [raw_issue()], "nextPageToken": "next-2"}
    page = run(jira((200, reply), seen=seen).search_issues(ME, "project = SUP", "next-1", 20))
    assert (seen[0].method, seen[0].url.path) == ("POST", f"{API}/search/jql")
    body = json.loads(seen[0].content)
    assert (body["jql"], body["maxResults"], body["nextPageToken"]) == ("project = SUP", 20, "next-1")
    assert "summary" in body["fields"]
    assert (page.issues[0].key, page.next_page_token) == ("SUP-12", "next-2")


def test_projects_are_paged_by_position():
    seen = []
    reply = {"values": [{"id": "1", "key": "SUP", "name": "Support"}], "isLast": False}
    page = run(jira((200, reply), seen=seen).list_projects(ME, "5", 1))
    assert dict(seen[0].url.params) == {"startAt": "5", "maxResults": "1"}
    assert (page.projects[0].key, page.next_page_token) == ("SUP", "6")


def test_a_bad_page_token_sends_nothing():
    seen = []
    with pytest.raises(ConnectorError) as caught:
        run(jira(seen=seen).list_projects(ME, "x"))
    assert (caught.value.code, seen) == ("INVALID_INPUT", [])


def test_issue_types_transitions_comments_and_users():
    types = {"issueTypes": [{"id": "1", "name": "Task", "subtask": False}]}
    moves = {"transitions": [{"id": "31", "name": "Done", "to": {"name": "Done"}}]}
    comment = {"id": "9", "author": {"accountId": "u1", "displayName": "Asha"},
               "body": to_adf("hello"), "created": "2026-12-01T09:00:00.000+0000"}
    people = [{"accountId": "u1", "displayName": "Asha", "emailAddress": "a@example.com"}]
    seen = []
    adapter = jira((200, types), (200, moves),
                   (200, {"comments": [comment], "total": 3, "startAt": 0}), (200, people), seen=seen)
    assert run(adapter.list_issue_types(ME, "SUP"))[0].name == "Task"
    assert run(adapter.list_transitions(ME, "SUP-12"))[0].to_status == "Done"
    page = run(adapter.list_comments(ME, "SUP-12", None, 1))
    assert (page.comments[0].text, page.comments[0].issue_key, page.next_page_token) == (
        "hello", "SUP-12", "1")
    assert run(adapter.search_users(ME, "asha", "SUP"))[0].email == "a@example.com"
    assert seen[-1].url.path == f"{API}/user/assignable/search"


# writes


def test_create_sends_the_document_format_and_the_fields():
    seen = []
    made = run(jira((201, {"id": "10", "key": "SUP-13"}), seen=seen).create_issue(
        ME, "SUP", "Bug",
        {"summary": "S", "description": "D", "assigneeId": "u1", "priority": "High",
         "labels": ["x"], "fields": {"customfield_1": 5, "summary": "ignored"}},
    ))
    assert made.key == "SUP-13"
    assert json.loads(seen[0].content) == {"fields": {
        "customfield_1": 5, "summary": "S", "description": to_adf("D"),
        "assignee": {"accountId": "u1"}, "priority": {"name": "High"}, "labels": ["x"],
        "project": {"key": "SUP"}, "issuetype": {"name": "Bug"},
    }}


def test_update_transition_and_comment():
    seen = []
    comment = {"id": "9", "author": {"accountId": "u1", "displayName": "Asha"},
               "body": to_adf("hi"), "created": "2026-12-01T09:00:00.000+0000"}
    adapter = jira((204, None), (204, None), (201, comment), seen=seen)
    run(adapter.update_issue(ME, "SUP-12", {"summary": "new"}))
    run(adapter.transition_issue(ME, "SUP-12", "31"))
    assert run(adapter.add_comment(ME, "SUP-12", "hi")).id == "9"
    assert [(r.method, r.url.path) for r in seen] == [
        ("PUT", f"{API}/issue/SUP-12"),
        ("POST", f"{API}/issue/SUP-12/transitions"),
        ("POST", f"{API}/issue/SUP-12/comment"),
    ]
    assert json.loads(seen[1].content) == {"transition": {"id": "31"}}


# failures


@pytest.mark.parametrize(
    "status, code",
    [(401, "NEEDS_RECONNECT"), (403, "FORBIDDEN"), (404, "NOT_FOUND"), (400, "INVALID_INPUT"),
     (500, "PROVIDER_ERROR"), (302, "PROVIDER_ERROR")],
)
def test_statuses_become_our_codes(status, code):
    with pytest.raises(ConnectorError) as caught:
        run(jira((status, {"errorMessages": ["SECRET-DETAIL"]})).get_issue(ME, "SUP-1"))
    assert caught.value.code == code
    assert "SECRET-DETAIL" not in caught.value.message


def test_rate_limits_carry_the_wait():
    with pytest.raises(ConnectorError) as caught:
        run(jira((429, {}, {"Retry-After": "7"})).get_issue(ME, "SUP-1"))
    assert (caught.value.code, caught.value.retry_after_seconds) == ("RATE_LIMITED", 7)


def test_a_refused_field_is_named_not_quoted():
    body = {"errors": {"priority": "SECRET-DETAIL"}, "errorMessages": []}
    with pytest.raises(ConnectorError) as caught:
        run(jira((400, body)).update_issue(ME, "SUP-1", {"priority": "Nope"}))
    assert "priority" in caught.value.message
    assert "SECRET-DETAIL" not in caught.value.message


@pytest.mark.parametrize("reply", [httpx.ReadTimeout("t"), (502, {})])
def test_a_write_with_no_confirmed_answer_is_outcome_unknown(reply):
    with pytest.raises(ConnectorError) as caught:
        run(jira(reply).add_comment(ME, "SUP-1", "hi"))
    assert (caught.value.code, caught.value.retryable) == ("OUTCOME_UNKNOWN", False)


def test_a_write_that_never_left_can_be_retried():
    with pytest.raises(ConnectorError) as caught:
        run(jira(httpx.ConnectError("no")).add_comment(ME, "SUP-1", "hi"))
    assert (caught.value.code, caught.value.retryable) == ("PROVIDER_ERROR", True)


def test_a_credential_without_a_site_needs_reconnecting():
    with pytest.raises(ConnectorError) as caught:
        run(jira().get_issue(OAuthCredential("t"), "SUP-1"))
    assert caught.value.code == "NEEDS_RECONNECT"
