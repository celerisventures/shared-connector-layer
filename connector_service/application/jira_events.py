"""Jira webhooks: check the caller, queue, then re-read with each watcher's own token.

The webhook's token does not sign the body, and Jira may send changes the
connected account cannot open, so what is published is what that account can read.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from connector_service.application.credentials import get_credential, marking_refusals
from connector_service.application.credentials import wait_for_lock
from connector_service.application.events import publish_event
from connector_service.application.issue_watches import WATCH_LOCK_SECONDS, lock_name, register
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job
from connector_service.ports.issue_watch_service import IssueWatchService
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

FETCH_JOB = "jira.event.fetch"
REFRESH_JOB = "jira.watch.refresh"
REFRESH_WITHIN = timedelta(days=7)
SEEN_SECONDS = 3600
CLOCK_LEEWAY_SECONDS = 60

_EVENTS = {
    "jira:issue_created": "issue.created",
    "jira:issue_updated": "issue.updated",
    "jira:issue_deleted": "issue.deleted",
    "comment_created": "comment.created",
    "comment_updated": "comment.updated",
    "comment_deleted": "comment.deleted",
}
_ISSUE_KEY = re.compile(r"([A-Z][A-Z0-9_]+)-[1-9][0-9]*")


def _decoded(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def signed_by_jira(secret: str, authorization: str, now: float | None = None) -> bool:
    """`Bearer <JWT>`, HS256 with the app's client secret."""
    if not secret or not authorization.startswith("Bearer "):
        return False
    try:
        head, payload, signature = authorization[7:].split(".")
        if json.loads(_decoded(head)).get("alg") != "HS256":
            return False
        expected = hmac.new(secret.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _decoded(signature)):
            return False
        expires = json.loads(_decoded(payload)).get("exp")
        if expires is None:
            return True
        return float(expires) >= (time.time() if now is None else now) - CLOCK_LEEWAY_SECONDS
    except (ValueError, TypeError, AttributeError):
        return False


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def _account(person) -> str | None:
    return _object(person).get("accountId")


async def _watches(store: MetadataStoreService, webhook_id: str, self_url: str) -> list:
    """Watches this delivery is for. The site comes from the address Jira gives the
    issue: the site's own, or Atlassian's gateway with the site id in the path."""
    address = urlsplit(self_url)
    host = address.hostname or ""
    if host != "api.atlassian.com":
        return await store.find_issue_watches(webhook_id, host)
    parts = address.path.split("/")  # /ex/jira/<site id>/rest/...
    if parts[1:3] != ["ex", "jira"] or len(parts) < 4:
        return []
    return [
        w for w in await store.list_issue_watches()
        if (w.webhook_id, w.site_id) == (webhook_id, parts[3])
    ]


async def receive_jira(
    *,
    settings: Settings,
    store: MetadataStoreService,
    queue: TaskQueueService,
    body: dict,
    delivery_id: str,
) -> None:
    """Queue one job per watching connection. Never calls Jira."""
    kind = _EVENTS.get(str(body.get("webhookEvent")))
    issue, comment = _object(body.get("issue")), _object(body.get("comment"))
    key = str(issue.get("key") or "")
    matched = _ISSUE_KEY.fullmatch(key)
    if kind is None or matched is None:
        return
    self_url = str(issue.get("self") or comment.get("self") or "")
    project = matched[1]
    comment_id = str(comment.get("id") or "")
    if kind.startswith("comment.") and not comment_id.isdigit():
        return
    actor = (
        _account(body.get("user"))
        or _account(comment.get("updateAuthor"))
        or _account(comment.get("author"))
    )
    changes = [
        {"field": c.get("field"), "from": c.get("fromString"), "to": c.get("toString")}
        for c in _object(body.get("changelog")).get("items") or []
        if isinstance(c, dict)
    ]
    # Jira also reports each comment as an issue update; the comment event covers it.
    for_comment = str(body.get("issue_event_type_name") or "").startswith("issue_comment")
    if kind == "issue.updated" and for_comment and not changes:
        return
    ids = body.get("matchedWebhookIds")
    for webhook_id in ids if isinstance(ids, list) else []:
        for watch in await _watches(store, str(webhook_id), self_url):
            if project not in watch.projects:
                continue
            seen = f"jira-event:{watch.connection_id}:{delivery_id}"
            token = await store.acquire_lock(seen, SEEN_SECONDS)
            if token is None:
                continue  # Jira is sending it again
            try:
                await queue.enqueue(
                    FETCH_JOB,
                    {
                        "connection_id": watch.connection_id,
                        "product_id": watch.product_id,
                        "type": kind,
                        "issue_id": str(issue.get("id") or ""),
                        "issue_key": key,
                        "project_key": project,
                        "comment_id": comment_id or None,
                        "actor_id": actor,
                        "changes": changes,
                        "delivery_id": delivery_id,
                    },
                    dedupe_key=f"jira:{watch.connection_id}:{delivery_id}",
                )
            except Exception:
                await store.release_lock(seen, token)  # let Jira's retry through
                raise


def build_jira_fetch_handler(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    queue: TaskQueueService,
):
    async def on_fetch(job: Job) -> None:
        p = job.payload
        connection = await store.get_connection(Scope(p["product_id"]), p["connection_id"])
        watch = await store.get_issue_watch(p["connection_id"])
        if connection is None or connection.status != "connected" or watch is None:
            return
        if p["project_key"] not in watch.projects:
            return  # unwatched since the job was queued
        kind, key = p["type"], p["issue_key"]
        issue = comment = None
        if kind != "issue.deleted":  # nothing is left to read
            adapter = adapters.get("jira", use_fake=settings.use_fake_adapters)
            try:
                async with marking_refusals(store, connection):
                    credential = await get_credential(
                        store=store, secrets=secrets, oauth_adapters=oauth_adapters,
                        connection=connection,
                    )
                    issue = await adapter.get_issue(credential, key)
                    if kind in ("comment.created", "comment.updated"):
                        comment = await adapter.get_comment(credential, key, p["comment_id"])
            except ConnectorError as error:
                if error.code in ("NOT_FOUND", "FORBIDDEN", "NEEDS_RECONNECT"):
                    return  # not this account's to see
                raise
            if kind == "comment.deleted":
                issue = None  # the read only proved access
        await publish_event(
            queue=queue,
            settings=settings,
            connection=connection,
            event_type=kind,
            key=p["delivery_id"],
            data={
                "issueKey": key,
                "issueId": p["issue_id"],
                "projectKey": p["project_key"],
                "summary": issue.summary if issue else None,
                "status": issue.status if issue else None,
                "assigneeId": issue.assignee_id if issue else None,
                "actorId": p["actor_id"],
                "changes": p["changes"],
                "commentId": p["comment_id"],
                "text": comment.text if comment else None,
                "url": f"https://{connection.account_label}/browse/{key}",
                "fromConnectedUser": p["actor_id"] == watch.user_id,
            },
        )

    return on_fetch


async def issue_watch_sweep(
    *, settings: Settings, store: MetadataStoreService, queue: TaskQueueService
) -> None:
    """Jira drops a webhook after 30 days unless it is extended."""
    now = datetime.now(timezone.utc)
    for watch in await store.list_issue_watches():
        if watch.expires_at - now <= REFRESH_WITHIN:
            await queue.enqueue(
                REFRESH_JOB,
                {"connection_id": watch.connection_id, "product_id": watch.product_id},
                dedupe_key=f"jira.refresh:{watch.connection_id}",
            )


def build_jira_refresh_handlers(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
):
    async def on_refresh(job: Job) -> None:
        connection_id = job.payload["connection_id"]
        connection = await store.get_connection(Scope(job.payload["product_id"]), connection_id)
        watch = await store.get_issue_watch(connection_id)
        if connection is None or connection.status != "connected" or watch is None:
            return
        adapter = adapters.get("jira", use_fake=settings.use_fake_adapters)
        if not isinstance(adapter, IssueWatchService):
            return
        async with marking_refusals(store, connection):
            # Before the watch lock: disconnect holds the refresh lock while it takes that one.
            credential = await get_credential(
                store=store, secrets=secrets, oauth_adapters=oauth_adapters, connection=connection
            )
            lock = lock_name(watch.site_id, watch.user_id)
            token = await wait_for_lock(store, lock, WATCH_LOCK_SECONDS)
            try:
                watch = await store.get_issue_watch(connection_id)
                if watch is None:
                    return
                if watch.webhook_id in await adapter.list_webhooks(credential):
                    until = await adapter.refresh_webhook(credential, watch.webhook_id)
                    await store.save_issue_watch(replace(watch, expires_at=until))
                else:
                    await register(
                        store=store, settings=settings, adapter=adapter, credential=credential,
                        wanted=watch, old=None,
                    )
            finally:
                await store.release_lock(lock, token)

    return {REFRESH_JOB: on_refresh}
