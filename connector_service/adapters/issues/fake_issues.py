"""Made-up Jira. Projects FAKE and DEMO, one issue FAKE-1."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from connector_service.core.errors import ConnectorError
from connector_service.core.issues import (
    Comment, CommentPage, CreatedIssue, Issue, IssuePage, IssueType, IssueUser, IssueWebhook,
    Project, ProjectPage, Transition,
)
from connector_service.ports.issue_service import IssueService
from connector_service.ports.issue_watch_service import IssueWatchService

_WHEN = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
_PROJECTS = (Project("10000", "FAKE", "Fake project"), Project("10001", "DEMO", "Demo project"))
_USER = IssueUser("fake-user", "Fake User", "fake.user@example.com")


def _missing() -> ConnectorError:
    return ConnectorError("NOT_FOUND", "Not found in Jira")


def _issue(key: str) -> Issue:
    if key != "FAKE-1":
        raise _missing()
    return Issue(
        "1", "FAKE-1", "FAKE", "A made-up issue", "To Do", "Task",
        None, None, [], None, _WHEN, _WHEN,
    )


class FakeIssues(IssueService, IssueWatchService):
    def __init__(self) -> None:
        self.webhooks: dict[str, tuple[str, tuple[str, ...]]] = {}  # id -> (url, projects)
        self._made = 0

    async def register_webhook(self, credential, url, projects) -> IssueWebhook:
        self._made += 1
        self.webhooks[str(self._made)] = (url, tuple(projects))
        return IssueWebhook(str(self._made), datetime.now(timezone.utc) + timedelta(days=30))

    async def refresh_webhook(self, credential, webhook_id) -> datetime:
        return datetime.now(timezone.utc) + timedelta(days=30)

    async def delete_webhook(self, credential, webhook_id) -> None:
        self.webhooks.pop(webhook_id, None)

    async def list_webhooks(self, credential) -> list[str]:
        return list(self.webhooks)

    async def list_projects(self, credential, page_token=None, limit=50) -> ProjectPage:
        return ProjectPage(list(_PROJECTS)[:limit])

    async def get_project(self, credential, project_key) -> Project:
        for project in _PROJECTS:
            if project.key == project_key:
                return project
        raise _missing()

    async def list_issue_types(self, credential, project_key) -> list[IssueType]:
        await self.get_project(credential, project_key)
        return [IssueType("10001", "Task", False), IssueType("10002", "Bug", False)]

    async def search_issues(self, credential, jql, page_token=None, limit=50) -> IssuePage:
        return IssuePage([_issue("FAKE-1")])

    async def get_issue(self, credential, issue_key) -> Issue:
        return _issue(issue_key)

    async def create_issue(self, credential, project_key, issue_type, changes) -> CreatedIssue:
        await self.get_project(credential, project_key)
        return CreatedIssue("2", f"{project_key}-2")

    async def update_issue(self, credential, issue_key, changes) -> None:
        _issue(issue_key)

    async def list_transitions(self, credential, issue_key) -> list[Transition]:
        _issue(issue_key)
        return [Transition("31", "Done", "Done")]

    async def transition_issue(self, credential, issue_key, transition_id) -> None:
        _issue(issue_key)

    async def add_comment(self, credential, issue_key, text) -> Comment:
        _issue(issue_key)
        return Comment("100", issue_key, _USER.id, _USER.name, text, _WHEN)

    async def get_comment(self, credential, issue_key, comment_id) -> Comment:
        _issue(issue_key)
        return Comment(comment_id, issue_key, _USER.id, _USER.name, "A made-up comment", _WHEN)

    async def list_comments(self, credential, issue_key, page_token=None, limit=50) -> CommentPage:
        _issue(issue_key)
        return CommentPage([await self.get_comment(credential, issue_key, "100")])

    async def search_users(self, credential, query, project_key=None) -> list[IssueUser]:
        return [_USER]

    async def me(self, credential) -> IssueUser:
        return _USER
