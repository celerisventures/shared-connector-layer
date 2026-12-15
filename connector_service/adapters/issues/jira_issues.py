"""Jira Cloud as an IssueService (REST API v3)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import httpx

from connector_service.adapters.issues.adf import from_adf, to_adf
from connector_service.adapters.issues.jira_api import call_jira, unexpected
from connector_service.core.errors import ConnectorError
from connector_service.core.issues import (
    Comment, CommentPage, CreatedIssue, Issue, IssuePage, IssueType, IssueUser, IssueWebhook,
    Project, ProjectPage, Transition,
)
from connector_service.ports.issue_service import IssueService
from connector_service.ports.issue_watch_service import IssueWatchService

ISSUE_FIELDS = (
    "summary", "status", "issuetype", "assignee", "priority", "labels", "description",
    "created", "updated", "project",
)
MAX_PAGE = 100
WEBHOOK_EVENTS = (
    "jira:issue_created", "jira:issue_updated", "jira:issue_deleted",
    "comment_created", "comment_updated", "comment_deleted",
)
WEBHOOK_LIFETIME = timedelta(days=30)


@contextmanager
def _reading():
    """An answer that is not the shape Jira documents."""
    try:
        yield
    except (KeyError, TypeError, ValueError, AttributeError):
        raise unexpected() from None


def _position(page_token: str | None) -> int:
    if page_token is None:
        return 0
    if not page_token.isdigit():
        raise ConnectorError("INVALID_INPUT", "pageToken is not valid")
    return int(page_token)


def _issue(raw: dict) -> Issue:
    with _reading():
        f = raw["fields"]
        return Issue(
            id=str(raw["id"]),
            key=raw["key"],
            project_key=f["project"]["key"],
            summary=f.get("summary") or "",
            status=f["status"]["name"],
            issue_type=f["issuetype"]["name"],
            assignee_id=(f.get("assignee") or {}).get("accountId"),
            priority=(f.get("priority") or {}).get("name"),
            labels=list(f.get("labels") or []),
            description=from_adf(f.get("description")),
            created_at=datetime.fromisoformat(f["created"]),
            updated_at=datetime.fromisoformat(f["updated"]),
        )


def _comment(raw: dict, issue_key: str) -> Comment:
    with _reading():
        author = raw.get("author") or {}
        return Comment(
            id=str(raw["id"]),
            issue_key=issue_key,
            author_id=author.get("accountId", ""),
            author_name=author.get("displayName", ""),
            text=from_adf(raw.get("body")) or "",
            created_at=datetime.fromisoformat(raw["created"]),
        )


def _user(raw: dict) -> IssueUser:
    with _reading():
        return IssueUser(raw["accountId"], raw.get("displayName", ""), raw.get("emailAddress") or None)


def _fields(changes: dict) -> dict:
    fields = dict(changes.get("fields") or {})
    if "summary" in changes:
        fields["summary"] = changes["summary"]
    if "description" in changes:
        fields["description"] = to_adf(changes["description"])
    if "assigneeId" in changes:
        fields["assignee"] = {"accountId": changes["assigneeId"]}
    if "priority" in changes:
        fields["priority"] = {"name": changes["priority"]}
    if "labels" in changes:
        fields["labels"] = changes["labels"]
    return fields


class JiraIssues(IssueService, IssueWatchService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _call(self, method: str, path: str, credential, **kwargs):
        return await call_jira(
            method, path, credential=credential, transport=self._transport, **kwargs
        )

    async def list_projects(self, credential, page_token=None, limit=50) -> ProjectPage:
        start = _position(page_token)
        body = await self._call(
            "GET", "project/search", credential,
            params={"startAt": start, "maxResults": min(limit, MAX_PAGE)},
        )
        with _reading():
            found = [Project(str(p["id"]), p["key"], p["name"]) for p in body["values"]]
            more = not body.get("isLast", True) and found
        return ProjectPage(found, str(start + len(found)) if more else None)

    async def _project(self, credential, project_key: str) -> dict:
        return await self._call("GET", f"project/{project_key}", credential)

    async def get_project(self, credential, project_key) -> Project:
        body = await self._project(credential, project_key)
        with _reading():
            return Project(str(body["id"]), body["key"], body["name"])

    async def list_issue_types(self, credential, project_key) -> list[IssueType]:
        body = await self._project(credential, project_key)
        with _reading():
            return [
                IssueType(str(t["id"]), t["name"], bool(t.get("subtask")))
                for t in body["issueTypes"]
            ]

    async def search_issues(self, credential, jql, page_token=None, limit=50) -> IssuePage:
        query = {"jql": jql, "maxResults": min(limit, MAX_PAGE), "fields": list(ISSUE_FIELDS)}
        if page_token is not None:
            query["nextPageToken"] = page_token
        body = await self._call("POST", "search/jql", credential, json=query)
        with _reading():
            return IssuePage([_issue(i) for i in body["issues"]], body.get("nextPageToken"))

    async def get_issue(self, credential, issue_key) -> Issue:
        return _issue(await self._call(
            "GET", f"issue/{issue_key}", credential, params={"fields": ",".join(ISSUE_FIELDS)}
        ))

    async def create_issue(self, credential, project_key, issue_type, changes) -> CreatedIssue:
        fields = _fields(changes)
        fields["project"] = {"key": project_key}
        fields["issuetype"] = {"name": issue_type}
        body = await self._call("POST", "issue", credential, json={"fields": fields}, writes=True)
        with _reading():
            return CreatedIssue(str(body["id"]), body["key"])

    async def update_issue(self, credential, issue_key, changes) -> None:
        await self._call(
            "PUT", f"issue/{issue_key}", credential, json={"fields": _fields(changes)}, writes=True
        )

    async def list_transitions(self, credential, issue_key) -> list[Transition]:
        body = await self._call("GET", f"issue/{issue_key}/transitions", credential)
        with _reading():
            return [
                Transition(str(t["id"]), t["name"], t["to"]["name"]) for t in body["transitions"]
            ]

    async def transition_issue(self, credential, issue_key, transition_id) -> None:
        await self._call(
            "POST", f"issue/{issue_key}/transitions", credential,
            json={"transition": {"id": transition_id}}, writes=True,
        )

    async def add_comment(self, credential, issue_key, text) -> Comment:
        body = await self._call(
            "POST", f"issue/{issue_key}/comment", credential,
            json={"body": to_adf(text)}, writes=True,
        )
        return _comment(body, issue_key)

    async def get_comment(self, credential, issue_key, comment_id) -> Comment:
        return _comment(
            await self._call("GET", f"issue/{issue_key}/comment/{comment_id}", credential), issue_key
        )

    async def list_comments(self, credential, issue_key, page_token=None, limit=50) -> CommentPage:
        start = _position(page_token)
        body = await self._call(
            "GET", f"issue/{issue_key}/comment", credential,
            params={"startAt": start, "maxResults": min(limit, MAX_PAGE), "orderBy": "created"},
        )
        with _reading():
            found = [_comment(c, issue_key) for c in body["comments"]]
            end = start + len(found)
            more = found and end < body.get("total", end)
        return CommentPage(found, str(end) if more else None)

    async def search_users(self, credential, query, project_key=None) -> list[IssueUser]:
        path, params = "user/search", {"query": query}
        if project_key:
            path, params = "user/assignable/search", {"project": project_key, "query": query}
        body = await self._call("GET", path, credential, params=params)
        with _reading():
            return [_user(u) for u in body]

    async def me(self, credential) -> IssueUser:
        return _user(await self._call("GET", "myself", credential))

    async def register_webhook(self, credential, url, projects) -> IssueWebhook:
        names = ",".join(f'"{key}"' for key in projects)  # keys are checked by the caller
        body = await self._call("POST", "webhook", credential, json={
            "url": url,
            "webhooks": [{"jqlFilter": f"project IN ({names})", "events": list(WEBHOOK_EVENTS)}],
        })
        with _reading():
            result = body["webhookRegistrationResult"][0]
            made = result.get("createdWebhookId")
        if made is None:
            raise ConnectorError("PROVIDER_ERROR", "Jira would not register the webhook")
        return IssueWebhook(str(made), datetime.now(timezone.utc) + WEBHOOK_LIFETIME)

    async def refresh_webhook(self, credential, webhook_id) -> datetime:
        body = await self._call(
            "PUT", "webhook/refresh", credential, json={"webhookIds": [int(webhook_id)]}
        )
        try:
            return datetime.fromisoformat(body["expirationDate"])
        except (KeyError, TypeError, ValueError):
            return datetime.now(timezone.utc) + WEBHOOK_LIFETIME

    async def delete_webhook(self, credential, webhook_id) -> None:
        await self._call("DELETE", "webhook", credential, json={"webhookIds": [int(webhook_id)]})

    async def list_webhooks(self, credential) -> list[str]:
        body = await self._call(
            "GET", "webhook", credential, params={"startAt": 0, "maxResults": MAX_PAGE}
        )
        with _reading():
            return [str(hook["id"]) for hook in body["values"]]
