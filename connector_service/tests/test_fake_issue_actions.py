"""The Jira actions in fake mode, through the real app."""

from datetime import datetime, timezone

import pytest

from connector_service.application.issue_actions import build_jql
from connector_service.core.errors import ConnectorError
from connector_service.tests.test_fake_actions import (
    HEADERS,
    assert_error,
    connect,
    data,
    make_client,
)

WRITES = {"issue.create", "issue.update", "issue.transition", "comment.add"}
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def client():
    return make_client()


def run(client, action, payload=None):
    connection_id = connect(client, "jira")["id"]
    headers = dict(HEADERS)
    if action in WRITES:
        headers["Idempotency-Key"] = f"key-jira-{action}"
    return client.post(
        f"/v1/connections/{connection_id}/actions/{action}", headers=headers, json=payload or {}
    )


def test_jira_is_listed_with_its_actions(client):
    listed = data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    jira = next(c for c in listed if c["id"] == "jira")
    assert jira["type"] == "issues"
    assert {a["name"] for a in jira["actions"] if a["writes"]} == WRITES


@pytest.mark.parametrize(
    "action, payload",
    [
        ("project.list", {}),
        ("issueType.list", {"projectKey": "FAKE"}),
        ("issue.search", {"projectKey": "FAKE"}),
        ("issue.get", {"issueKey": "FAKE-1"}),
        ("issue.create", {"projectKey": "FAKE", "issueType": "Task", "summary": "s"}),
        ("issue.update", {"issueKey": "FAKE-1", "summary": "new"}),
        ("issue.transitions", {"issueKey": "FAKE-1"}),
        ("issue.transition", {"issueKey": "FAKE-1", "transitionId": "31"}),
        ("comment.add", {"issueKey": "FAKE-1", "text": "hello"}),
        ("comment.list", {"issueKey": "FAKE-1"}),
        ("user.search", {"query": "fake"}),
        ("user.findByEmail", {"email": "FAKE.USER@example.com"}),
    ],
)
def test_every_jira_action_answers_in_fake_mode(client, action, payload):
    data(run(client, action, payload))


def test_a_lower_case_key_works(client):
    got = data(run(client, "issue.get", {"issueKey": "fake-1"}))
    assert (got["key"], got["assignee_id"], got["priority"]) == ("FAKE-1", None, None)
    assert got["url"] == "https://fake.atlassian.net/browse/FAKE-1"


@pytest.mark.parametrize("key", ["FAKE-1/../x", 'A" OR 1', "FAKE-0", ""])
def test_a_bad_key_is_refused(client, key):
    assert_error(run(client, "issue.get", {"issueKey": key}), 400, "INVALID_INPUT")


@pytest.mark.parametrize(
    "action, payload",
    [
        ("issue.update", {"issueKey": "FAKE-1"}),
        ("issue.update", {"issueKey": "FAKE-1", "labels": ["two words"]}),
        ("issue.update", {"issueKey": "FAKE-1", "fields": {"project": {"key": "X"}}}),
        ("issue.transition", {"issueKey": "FAKE-1", "transitionId": "31/../1"}),
    ],
)
def test_a_bad_change_is_refused(client, action, payload):
    assert_error(run(client, action, payload), 400, "INVALID_INPUT")


def test_jql_is_built_and_escaped():
    payload = {"projectKey": "sup", "text": 'a"b', "updatedAfter": "2026-12-12T09:00:00Z"}
    assert build_jql(payload, now=NOW) == (
        'project = "SUP" AND text ~ "a\\"b" AND updated >= -60m ORDER BY updated DESC'
    )


@pytest.mark.parametrize("payload", [{}, {"jql": "project = X", "status": "Done"}])
def test_search_needs_exactly_one_way_of_asking(payload):
    with pytest.raises(ConnectorError) as caught:
        build_jql(payload, now=NOW)
    assert caught.value.code == "INVALID_INPUT"
