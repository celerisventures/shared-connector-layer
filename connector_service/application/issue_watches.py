"""project.watch / unwatch / watched: one Jira webhook per connection."""

from __future__ import annotations

import logging
from dataclasses import replace

from connector_service.application.credentials import wait_for_lock
from connector_service.config.settings import Settings
from connector_service.core.connections import Connection
from connector_service.core.errors import ConnectorError
from connector_service.core.issues import IssueWatch
from connector_service.ports.issue_watch_service import IssueWatchService
from connector_service.ports.metadata_store_service import MetadataStoreService

log = logging.getLogger("connector_service")

MAX_WEBHOOKS = 5  # Jira's limit per app, account and site
# Longer than registering can take: several Jira calls, each with its own timeout.
WATCH_LOCK_SECONDS = 180


def webhook_url(settings: Settings) -> str:
    base = settings.public_base_url.rstrip("/")
    if not base:
        raise ConnectorError("INTERNAL_ERROR", "PUBLIC_BASE_URL must be set for Jira watches")
    return f"{base}/v1/webhooks/jira"


def lock_name(site_id: str, user_id: str) -> str:
    return f"jira-watch:{site_id}:{user_id}"


async def _drop(adapter: IssueWatchService, credential, webhook_id: str) -> None:
    """A webhook we cannot delete expires by itself, and its calls match nothing."""
    try:
        await adapter.delete_webhook(credential, webhook_id)
    except ConnectorError as error:
        log.error("Jira webhook delete failed: %s", error.code)


async def register(
    *,
    store: MetadataStoreService,
    settings: Settings,
    adapter: IssueWatchService,
    credential,
    wanted: IssueWatch,
    old: IssueWatch | None,
) -> None:
    """Registers a webhook for `wanted.projects`, saves it, then removes `old`'s.

    The caller holds the account's lock.
    """
    url = webhook_url(settings)
    live = set(await adapter.list_webhooks(credential))
    recorded = {
        w.webhook_id
        for w in await store.list_issue_watches()
        if (w.site_id, w.user_id) == (wanted.site_id, wanted.user_id)
    }
    # Only when room is needed: an unknown one may be another deployment's.
    if len(live) >= MAX_WEBHOOKS:
        for leftover in live - recorded:
            await _drop(adapter, credential, leftover)
        live &= recorded
    old_id = old.webhook_id if old and old.webhook_id in live else None
    if len(live) >= MAX_WEBHOOKS:
        if old_id is None:
            raise ConnectorError(
                "FORBIDDEN", "This Jira account already has as many webhooks as Jira allows"
            )
        await _drop(adapter, credential, old_id)  # make room first
        old_id = None
    hook = await adapter.register_webhook(credential, url, wanted.projects)
    await store.save_issue_watch(replace(wanted, webhook_id=hook.id, expires_at=hook.expires_at))
    if old_id and old_id != hook.id:
        await _drop(adapter, credential, old_id)


def _watcher(adapter) -> IssueWatchService:
    if not isinstance(adapter, IssueWatchService):
        raise ConnectorError("INTERNAL_ERROR", "This connector cannot watch projects")
    return adapter


async def watch_project(
    *,
    store: MetadataStoreService,
    settings: Settings,
    connection: Connection,
    credential,
    adapter,
    key: str,
) -> dict:
    watcher = _watcher(adapter)
    webhook_url(settings)  # fail before asking Jira anything
    await adapter.get_project(credential, key)  # this account can open it
    user = await adapter.me(credential)
    site_id = connection.account_id or ""
    lock = lock_name(site_id, user.id)
    token = await wait_for_lock(store, lock, WATCH_LOCK_SECONDS)
    try:
        old = await store.get_issue_watch(connection.id)
        if old is None or key not in old.projects:
            projects = tuple(sorted({*(old.projects if old else ()), key}))
            wanted = IssueWatch(
                connection.id, connection.scope.product_id, site_id, connection.account_label,
                user.id, "", projects, None,
            )
            await register(
                store=store, settings=settings, adapter=watcher, credential=credential,
                wanted=wanted, old=old,
            )
        return {"projectKey": key, "watching": True}
    finally:
        await store.release_lock(lock, token)


async def unwatch_project(
    *,
    store: MetadataStoreService,
    settings: Settings,
    connection: Connection,
    credential,
    adapter,
    key: str,
) -> dict:
    watcher = _watcher(adapter)
    done = {"projectKey": key, "watching": False}
    record = await store.get_issue_watch(connection.id)
    if record is None:
        return done
    lock = lock_name(record.site_id, record.user_id)
    token = await wait_for_lock(store, lock, WATCH_LOCK_SECONDS)
    try:
        record = await store.get_issue_watch(connection.id)
        if record is None or key not in record.projects:
            return done
        projects = tuple(p for p in record.projects if p != key)
        if not projects:
            await _drop(watcher, credential, record.webhook_id)
            await store.delete_issue_watch(connection.id)
        else:
            await register(
                store=store, settings=settings, adapter=watcher, credential=credential,
                wanted=replace(record, projects=projects), old=record,
            )
        return done
    finally:
        await store.release_lock(lock, token)


async def list_watched(*, store: MetadataStoreService, connection: Connection) -> dict:
    record = await store.get_issue_watch(connection.id)
    return {"projects": sorted(record.projects) if record else []}


async def remove_issue_watch(*, store, settings, adapters, connection, credential, **_) -> None:
    """Disconnect hook. Uses only the credential it is given, and never stops the disconnect."""
    record = await store.get_issue_watch(connection.id)
    if record is None:
        return
    lock = lock_name(record.site_id, record.user_id)
    token = await wait_for_lock(store, lock, WATCH_LOCK_SECONDS)
    try:
        record = await store.get_issue_watch(connection.id)
        if record is None:
            return
        try:
            if credential is not None:
                adapter = adapters.get("jira", use_fake=settings.use_fake_adapters)
                await adapter.delete_webhook(credential, record.webhook_id)
        except Exception as error:  # the webhook then expires by itself
            log.error("Jira webhook delete failed on disconnect: %s", type(error).__name__)
        await store.delete_issue_watch(connection.id)
    finally:
        await store.release_lock(lock, token)
