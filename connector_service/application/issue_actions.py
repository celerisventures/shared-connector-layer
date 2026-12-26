"""Jira's actions: projects, issues, comments and people."""

from __future__ import annotations

import math
import re
from dataclasses import replace
from datetime import datetime, timezone

from connector_service.application import issue_watches
from connector_service.application import fields as f
from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.application.disconnect_hooks import register_disconnect_hook
from connector_service.core.errors import ConnectorError
from connector_service.ports.issue_service import IssueService

_PROJECT_KEY = re.compile(r"[A-Z][A-Z0-9_]+")
_ISSUE_KEY = re.compile(r"[A-Z][A-Z0-9_]+-[1-9][0-9]*")
_DIGITS = re.compile(r"[0-9]+")
_FILTERS = ("projectKey", "status", "assigneeId", "text", "updatedAfter")


def _invalid(message: str) -> ConnectorError:
    return ConnectorError("INVALID_INPUT", message)


def _matching(payload: dict, name: str, pattern: re.Pattern) -> str:
    """Upper-cased and checked, so it is safe in a URL or a query."""
    value = read.text(payload, name).upper()
    if not pattern.fullmatch(value):
        raise _invalid(f"{name} is not valid")
    return value


def project_key(payload: dict, name: str = "projectKey") -> str:
    return _matching(payload, name, _PROJECT_KEY)


def issue_key(payload: dict) -> str:
    return _matching(payload, "issueKey", _ISSUE_KEY)


def _quoted(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_jql(payload: dict, *, now: datetime) -> str:
    raw = read.optional_text(payload, "jql")
    given = [name for name in _FILTERS if payload.get(name) is not None]
    if (raw is None) == (not given):
        raise _invalid(f"Give either jql, or one or more of: {', '.join(_FILTERS)}")
    if raw is not None:
        return raw
    parts = []
    if "projectKey" in given:
        parts.append(f"project = {_quoted(project_key(payload))}")
    if "status" in given:
        parts.append(f"status = {_quoted(read.text(payload, 'status'))}")
    if "assigneeId" in given:
        parts.append(f"assignee = {_quoted(read.text(payload, 'assigneeId'))}")
    if "text" in given:
        parts.append(f"text ~ {_quoted(read.text(payload, 'text'))}")
    if "updatedAfter" in given:
        # Minutes ago, so the account's time zone does not come into it.
        since = read.optional_time(payload, "updatedAfter")
        minutes = max(1, math.ceil((now - since).total_seconds() / 60))
        parts.append(f"updated >= -{minutes}m")
    return " AND ".join(parts) + " ORDER BY updated DESC"


def _changes(payload: dict) -> dict:
    changes: dict = {}
    for name in ("summary", "description", "assigneeId", "priority"):
        value = read.optional_text(payload, name)
        if value is not None:
            changes[name] = value
    labels = payload.get("labels")
    if labels is not None:
        if not isinstance(labels, list) or not all(
            isinstance(x, str) and x and not any(c.isspace() for c in x) for x in labels
        ):
            raise _invalid("labels must be a list of words without spaces")
        changes["labels"] = labels
    fields = payload.get("fields")
    if fields is not None:
        if not isinstance(fields, dict):
            raise _invalid("fields must be an object")
        if {"project", "issuetype"} & {str(k).lower() for k in fields}:
            raise _invalid("fields cannot set the project or issue type")
        changes["fields"] = fields
    return changes


def _with_url(item, connection):
    return replace(item, url=f"https://{connection.account_label}/browse/{item.key}")


async def list_projects(issues: IssueService, credential, payload: dict):
    return await issues.list_projects(
        credential, read.optional_text(payload, "pageToken"), read.limit(payload, 50)
    )


async def list_issue_types(issues: IssueService, credential, payload: dict):
    return {"issueTypes": await issues.list_issue_types(credential, project_key(payload))}


async def search_issues(issues: IssueService, credential, payload: dict, context):
    connection = context[1]
    page = await issues.search_issues(
        credential,
        build_jql(payload, now=datetime.now(timezone.utc)),
        read.optional_text(payload, "pageToken"),
        read.limit(payload, 50),
    )
    return replace(page, issues=[_with_url(i, connection) for i in page.issues])


async def get_issue(issues: IssueService, credential, payload: dict, context):
    return _with_url(await issues.get_issue(credential, issue_key(payload)), context[1])


async def create_issue(issues: IssueService, credential, payload: dict, context):
    key = project_key(payload)
    issue_type = read.text(payload, "issueType")
    read.text(payload, "summary")
    made = await issues.create_issue(credential, key, issue_type, _changes(payload))
    return _with_url(made, context[1])


async def update_issue(issues: IssueService, credential, payload: dict):
    key = issue_key(payload)
    changes = _changes(payload)
    if not changes:
        raise _invalid("Give at least one thing to change")
    await issues.update_issue(credential, key, changes)
    return {"issueKey": key, "updated": True}


async def list_transitions(issues: IssueService, credential, payload: dict):
    return {"transitions": await issues.list_transitions(credential, issue_key(payload))}


async def transition_issue(issues: IssueService, credential, payload: dict):
    key = issue_key(payload)
    transition = read.text(payload, "transitionId")
    if not _DIGITS.fullmatch(transition):
        raise _invalid("transitionId is not valid")
    await issues.transition_issue(credential, key, transition)
    return {"issueKey": key, "transitioned": True}


async def add_comment(issues: IssueService, credential, payload: dict):
    return await issues.add_comment(credential, issue_key(payload), read.text(payload, "text"))


async def list_comments(issues: IssueService, credential, payload: dict):
    return await issues.list_comments(
        credential,
        issue_key(payload),
        read.optional_text(payload, "pageToken"),
        read.limit(payload, 50),
    )


async def search_users(issues: IssueService, credential, payload: dict):
    project = project_key(payload) if payload.get("projectKey") is not None else None
    return {"users": await issues.search_users(credential, read.text(payload, "query"), project)}


async def find_user_by_email(issues: IssueService, credential, payload: dict):
    email = read.text(payload, "email").strip().lower()
    for user in await issues.search_users(credential, email):
        if (user.email or "").lower() == email:
            return user
    raise ConnectorError("NOT_FOUND", "No Jira user with a visible email like that")


async def watch_project(adapter, credential, payload: dict, context):
    store, connection, settings, _secrets, _oauth = context
    return await issue_watches.watch_project(
        store=store, settings=settings, connection=connection, credential=credential,
        adapter=adapter, key=project_key(payload),
    )


async def unwatch_project(adapter, credential, payload: dict, context):
    store, connection, settings, _secrets, _oauth = context
    return await issue_watches.unwatch_project(
        store=store, settings=settings, connection=connection, credential=credential,
        adapter=adapter, key=project_key(payload),
    )


async def watched_projects(adapter, credential, payload: dict, context):
    return await issue_watches.list_watched(store=context[0], connection=context[1])


def _register(name, handler, *, writes=False, needs_context=False, returns=None,
              returns_many=False, fields=None):
    register_action(
        "jira", name, handler, writes=writes, needs_context=needs_context,
        returns=returns, returns_many=returns_many, fields=fields,
    )


# What an issue's fields are called when creating or changing one.
_ISSUE_CHANGES = [
    f.longtext("description"),
    f.text("assigneeId", note="The account id, from user.search"),
    f.text("priority"),
    f.listing("labels", of="text", note="Single words, no spaces"),
]
# issue.search takes either jql, or one or more of these.
_SEARCH_FILTERS = [
    f.text("jql", note="A JQL query. Give this, or the filters below, not both"),
    f.text("projectKey", note="For example ENG"),
    f.text("status"),
    f.text("assigneeId"),
    f.text("text", note="Match words in the summary or description"),
    f.datetime_("updatedAfter"),
    f.page_token(),
    f.limit(),
]

_register("project.list", list_projects, returns="ProjectPage",
          fields=[f.page_token(), f.limit()])
# Wrapped as {"issueTypes": [...]} by the handler, so an object, not a list.
_register("issueType.list", list_issue_types, returns="object",
          fields=[f.text("projectKey", required=True)])
_register("issue.search", search_issues, needs_context=True, returns="IssuePage",
          fields=_SEARCH_FILTERS)
_register("issue.get", get_issue, needs_context=True, returns="Issue",
          fields=[f.text("issueKey", required=True, note="For example ENG-14")])
_register(
    "issue.create", create_issue, writes=True, needs_context=True, returns="CreatedIssue",
    fields=[
        f.text("projectKey", required=True),
        f.text("issueType", required=True, note="From issueType.list"),
        f.text("summary", required=True),
        *_ISSUE_CHANGES,
    ],
)
_register("issue.update", update_issue, writes=True, returns="object",
          fields=[f.text("issueKey", required=True), f.text("summary"), *_ISSUE_CHANGES])
_register("issue.transitions", list_transitions, returns="object",
          fields=[f.text("issueKey", required=True)])
_register(
    "issue.transition", transition_issue, writes=True, returns="object",
    fields=[
        f.text("issueKey", required=True),
        f.text("transitionId", required=True, note="From issue.transitions"),
    ],
)
_register("comment.add", add_comment, writes=True, returns="Comment",
          fields=[f.text("issueKey", required=True), f.longtext("text", required=True)])
_register("comment.list", list_comments, returns="CommentPage",
          fields=[f.text("issueKey", required=True), f.page_token(), f.limit()])
_register("user.search", search_users, returns="object",
          fields=[f.text("query", required=True), f.text("projectKey")])
_register("user.findByEmail", find_user_by_email, returns="IssueUser",
          fields=[f.text("email", required=True)])
_register("project.watch", watch_project, needs_context=True, returns="object",
          fields=[f.text("projectKey", required=True)])
_register("project.unwatch", unwatch_project, needs_context=True, returns="object",
          fields=[f.text("projectKey", required=True)])
_register("project.watched", watched_projects, needs_context=True, returns="object", fields=[])
register_disconnect_hook("jira", issue_watches.remove_issue_watch)
