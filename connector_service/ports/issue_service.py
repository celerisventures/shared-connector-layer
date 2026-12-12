"""What any issue tracker adapter must do. Text in and out is plain text."""

from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import Credential
from connector_service.core.issues import (
    Comment, CommentPage, CreatedIssue, Issue, IssuePage, IssueType, IssueUser, Project,
    ProjectPage, Transition,
)


class IssueService(ABC):
    """`changes` uses the payload's names: summary, description, assigneeId,
    priority, labels, fields."""

    @abstractmethod
    async def list_projects(
        self, credential: Credential, page_token: str | None = None, limit: int = 50
    ) -> ProjectPage: ...

    @abstractmethod
    async def get_project(self, credential: Credential, project_key: str) -> Project: ...

    @abstractmethod
    async def list_issue_types(self, credential: Credential, project_key: str) -> list[IssueType]: ...

    @abstractmethod
    async def search_issues(
        self, credential: Credential, jql: str, page_token: str | None = None, limit: int = 50
    ) -> IssuePage: ...

    @abstractmethod
    async def get_issue(self, credential: Credential, issue_key: str) -> Issue: ...

    @abstractmethod
    async def create_issue(
        self, credential: Credential, project_key: str, issue_type: str, changes: dict
    ) -> CreatedIssue: ...

    @abstractmethod
    async def update_issue(self, credential: Credential, issue_key: str, changes: dict) -> None: ...

    @abstractmethod
    async def list_transitions(self, credential: Credential, issue_key: str) -> list[Transition]: ...

    @abstractmethod
    async def transition_issue(
        self, credential: Credential, issue_key: str, transition_id: str
    ) -> None: ...

    @abstractmethod
    async def add_comment(self, credential: Credential, issue_key: str, text: str) -> Comment: ...

    @abstractmethod
    async def get_comment(
        self, credential: Credential, issue_key: str, comment_id: str
    ) -> Comment: ...

    @abstractmethod
    async def list_comments(
        self, credential: Credential, issue_key: str, page_token: str | None = None, limit: int = 50
    ) -> CommentPage: ...

    @abstractmethod
    async def search_users(
        self, credential: Credential, query: str, project_key: str | None = None
    ) -> list[IssueUser]: ...

    @abstractmethod
    async def me(self, credential: Credential) -> IssueUser: ...
