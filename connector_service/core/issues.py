"""Issue trackers (Jira): what actions reply with."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Project:
    id: str
    key: str
    name: str


@dataclass(frozen=True)
class ProjectPage:
    projects: list[Project]
    next_page_token: str | None = None


@dataclass(frozen=True)
class IssueType:
    id: str
    name: str
    subtask: bool


@dataclass(frozen=True)
class Issue:
    id: str
    key: str
    project_key: str
    summary: str
    status: str
    issue_type: str
    assignee_id: str | None
    priority: str | None
    labels: list[str]
    description: str | None
    created_at: datetime
    updated_at: datetime
    url: str | None = None


@dataclass(frozen=True)
class IssuePage:
    issues: list[Issue]
    next_page_token: str | None = None


@dataclass(frozen=True)
class CreatedIssue:
    id: str
    key: str
    url: str | None = None


@dataclass(frozen=True)
class Transition:
    id: str
    name: str
    to_status: str


@dataclass(frozen=True)
class Comment:
    id: str
    issue_key: str
    author_id: str
    author_name: str
    text: str
    created_at: datetime


@dataclass(frozen=True)
class CommentPage:
    comments: list[Comment]
    next_page_token: str | None = None


@dataclass(frozen=True)
class IssueUser:
    id: str
    name: str
    email: str | None


@dataclass(frozen=True)
class IssueWebhook:
    id: str
    expires_at: datetime


@dataclass(frozen=True)
class IssueWatch:
    """One connection's webhook: which projects, and whose account on which site."""

    connection_id: str
    product_id: str
    site_id: str
    site_host: str
    user_id: str
    webhook_id: str
    projects: tuple[str, ...]
    expires_at: datetime
