"""Teams Graph webhook intake, message fetch, and subscription renewal (T6–T8)."""

from __future__ import annotations

import hmac
import logging
import re
from datetime import datetime, timezone

from connector_service.application.chat_watches import (
    REFRESH_WITHIN,
    _expires_at,
    _subscribe_new,
    client_state,
    mark_watch_due,
)
from connector_service.application.credentials import LOCK_SECONDS, get_credential, marking_refusals, wait_for_lock
from connector_service.application.events import publish_event
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.chat import ChannelWatch
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.core.jobs import Job
from connector_service.ports.chat_watch_service import ChatWatchService
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

log = logging.getLogger("connector_service")

FETCH_JOB = "teams.message.fetch"
REFRESH_JOB = "teams.watch.refresh"
FETCH_ATTEMPTS = 8

_RESOURCE = re.compile(
    r"teams\('(?P<team>[^']+)'\)/channels\('(?P<channel>[^']+)'\)/messages\('(?P<message>[^']+)'\)"
    r"(?:/replies\('(?P<reply>[^']+)'\))?"
)


def _parse_resource(resource: str) -> tuple[str, str, str | None] | None:
    match = _RESOURCE.search(resource or "")
    if not match:
        return None
    target = f"{match['team']}/{match['channel']}"
    return target, match["message"], match["reply"]


async def receive_teams(
    *,
    settings: Settings,
    store: MetadataStoreService,
    queue: TaskQueueService,
    body: dict,
) -> None:
    """Queue fetch/refresh jobs. Never call Microsoft from the webhook path."""
    for entry in body.get("value") or []:
        if not isinstance(entry, dict):
            continue
        subscription_id = str(entry.get("subscriptionId") or "")
        if not subscription_id:
            continue
        watch = await store.find_watch_by_subscription(subscription_id)
        if watch is None:
            continue
        expected = client_state(settings.teams_webhook_secret, watch.tenant_id, watch.target)
        if not hmac.compare_digest(str(entry.get("clientState") or ""), expected):
            continue
        tenant = str(entry.get("tenantId") or "")
        if tenant and tenant != watch.tenant_id:
            continue
        if entry.get("lifecycleEvent"):
            await queue.enqueue(
                REFRESH_JOB,
                {
                    "tenant_id": watch.tenant_id,
                    "target": watch.target,
                    "lifecycle": str(entry.get("lifecycleEvent")),
                },
                dedupe_key=f"teams.refresh:{watch.subscription_id}:{entry.get('lifecycleEvent')}",
            )
            continue
        parsed = _parse_resource(str(entry.get("resource") or ""))
        if parsed is None:
            continue
        target, message_id, reply_id = parsed
        await queue.enqueue(
            FETCH_JOB,
            {
                "subscription_id": subscription_id,
                "target": target,
                "message_id": message_id,
                "reply_id": reply_id,
            },
            dedupe_key=f"teams.fetch:{subscription_id}:{message_id}:{reply_id or ''}",
        )


async def _credential_for_watcher(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    watcher,
) -> tuple | None:
    connection = await store.get_connection(Scope(watcher.product_id), watcher.connection_id)
    if connection is None or connection.status != "connected":
        return None
    try:
        async with marking_refusals(store, connection):
            credential = await get_credential(
                store=store,
                secrets=secrets,
                oauth_adapters=oauth_adapters,
                connection=connection,
            )
        return connection, credential
    except ConnectorError as error:
        if error.code == "NEEDS_RECONNECT":
            return None
        raise


async def fetch_message(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    queue: TaskQueueService,
    job: Job,
) -> None:
    """Fetch with each watcher's own token; publish only to those who can read it."""
    subscription_id = str(job.payload.get("subscription_id") or "")
    target = str(job.payload.get("target") or "")
    message_id = str(job.payload.get("message_id") or "")
    reply_id = job.payload.get("reply_id")
    reply_id = str(reply_id) if reply_id else None
    watch = await store.find_watch_by_subscription(subscription_id)
    if watch is None:
        return
    adapter = adapters.get("teams", use_fake=settings.use_fake_adapters)
    if not isinstance(adapter, ChatWatchService):
        return

    seen: set[tuple[str, str | None]] = set()
    last_error: ConnectorError | None = None
    fetched_ok = False
    for watcher in watch.watchers:
        pair = await _credential_for_watcher(
            store=store, secrets=secrets, oauth_adapters=oauth_adapters, watcher=watcher
        )
        if pair is None:
            continue
        connection, credential = pair
        try:
            message = await adapter.get_message(credential, target, message_id, reply_id)
        except ConnectorError as error:
            # Transient provider errors (429 / retryable) must fail the job so
            # the worker retries the whole fetch — do not skip this watcher.
            if error.retryable:
                raise
            last_error = error
            if error.code in ("FORBIDDEN", "NOT_FOUND", "NEEDS_RECONNECT"):
                continue
            raise
        fetched_ok = True
        if message.kind != "message" or message.from_app:
            continue
        key = (connection.scope.product_id, connection.reference)
        if key in seen:
            continue
        seen.add(key)
        await publish_event(
            queue=queue,
            settings=settings,
            connection=connection,
            event_type="message.received",
            key=f"{target}:{message.id}",
            data={
                "channelId": target,
                "userId": message.user_id,
                "userName": message.user_name,
                "text": message.text,
                "ts": message.id,
                "threadTs": message.reply_to_id,
                "fromConnectedUser": message.user_id == watcher.user_id,
            },
        )

    if not fetched_ok:
        if last_error is not None:
            raise last_error
        raise ConnectorError(
            "PROVIDER_ERROR", "No connected Teams watcher could fetch the message"
        )


async def refresh_watch(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    job: Job,
) -> None:
    tenant_id = str(job.payload.get("tenant_id") or "")
    target = str(job.payload.get("target") or "")
    lifecycle = str(job.payload.get("lifecycle") or "")
    lock = f"teams-watch:{tenant_id}:{target}"
    token = await wait_for_lock(store, lock, LOCK_SECONDS)
    try:
        watch = await store.get_watch(tenant_id, target)
        if watch is None:
            return
        adapter = adapters.get("teams", use_fake=settings.use_fake_adapters)
        if not isinstance(adapter, ChatWatchService):
            return
        await _refresh_locked(
            settings=settings,
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            adapter=adapter,
            watch=watch,
            lifecycle=lifecycle,
        )
    finally:
        await store.release_lock(lock, token)


async def _refresh_locked(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    adapter: ChatWatchService,
    watch: ChannelWatch,
    lifecycle: str,
) -> None:
    tenant_id = watch.tenant_id
    target = watch.target

    async def owner_pair():
        for watcher in watch.watchers:
            if watcher.connection_id != watch.owner_connection_id:
                continue
            return await _credential_for_watcher(
                store=store, secrets=secrets, oauth_adapters=oauth_adapters, watcher=watcher
            )
        return None

    async def any_pair():
        for watcher in watch.watchers:
            pair = await _credential_for_watcher(
                store=store, secrets=secrets, oauth_adapters=oauth_adapters, watcher=watcher
            )
            if pair is not None:
                return watcher, pair
        return None

    async def save_due() -> None:
        await store.save_watch(mark_watch_due(watch))

    recreate = lifecycle in ("subscriptionRemoved", "reauthorizationRequired")
    try:
        pair = await owner_pair()
        if pair is None:
            found = await any_pair()
            if found is None:
                return
            new_owner, (_connection, credential) = found
            try:
                sub_id, expires = await _subscribe_new(
                    watch=adapter,
                    credential=credential,
                    settings=settings,
                    tenant_id=tenant_id,
                    target=target,
                )
            except ConnectorError:
                log.error("Teams could not recreate subscription on refresh")
                await save_due()
                return
            await store.save_watch(
                ChannelWatch(
                    tenant_id,
                    target,
                    sub_id,
                    expires,
                    new_owner.connection_id,
                    watch.watchers,
                )
            )
            return

        _connection, credential = pair
        if recreate:
            try:
                await adapter.unsubscribe(credential, watch.subscription_id)
            except ConnectorError:
                pass
            try:
                sub_id, expires = await _subscribe_new(
                    watch=adapter,
                    credential=credential,
                    settings=settings,
                    tenant_id=tenant_id,
                    target=target,
                )
            except ConnectorError:
                log.error("Teams could not recreate subscription after lifecycle")
                await save_due()
                return
            await store.save_watch(
                ChannelWatch(
                    tenant_id, target, sub_id, expires, watch.owner_connection_id, watch.watchers
                )
            )
            return
        try:
            renewed = await adapter.renew(credential, watch.subscription_id, _expires_at())
            await store.save_watch(
                ChannelWatch(
                    tenant_id,
                    target,
                    renewed.id,
                    renewed.expires_at,
                    watch.owner_connection_id,
                    watch.watchers,
                )
            )
        except ConnectorError as error:
            if error.code == "NOT_FOUND":
                try:
                    sub_id, expires = await _subscribe_new(
                        watch=adapter,
                        credential=credential,
                        settings=settings,
                        tenant_id=tenant_id,
                        target=target,
                    )
                except ConnectorError:
                    log.error("Teams could not recreate subscription after renew miss")
                    await save_due()
                    return
                await store.save_watch(
                    ChannelWatch(
                        tenant_id,
                        target,
                        sub_id,
                        expires,
                        watch.owner_connection_id,
                        watch.watchers,
                    )
                )
                return
            raise
    except ConnectorError as error:
        # Transient Graph errors during lifecycle/sweep: mark due so the 600s
        # sweep retries even if the job's attempt budget is exhausted.
        if error.retryable:
            log.error("Teams refresh hit a transient error; marking watch due")
            await save_due()
        raise


async def watch_refresh_sweep(*, settings: Settings, store: MetadataStoreService, queue: TaskQueueService) -> None:
    now = datetime.now(timezone.utc)
    for watch in await store.list_watches():
        if watch.expires_at - now <= REFRESH_WITHIN:
            await queue.enqueue(
                REFRESH_JOB,
                {"tenant_id": watch.tenant_id, "target": watch.target, "lifecycle": "sweep"},
                dedupe_key=f"teams.refresh:{watch.subscription_id}:sweep",
            )


def build_teams_refresh_handlers(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    queue: TaskQueueService,
):
    async def on_refresh(job: Job) -> None:
        await refresh_watch(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            job=job,
        )

    return {REFRESH_JOB: on_refresh}


def build_teams_fetch_handler(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    queue: TaskQueueService,
):
    async def on_fetch(job: Job) -> None:
        await fetch_message(
            settings=settings,
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            queue=queue,
            job=job,
        )

    return on_fetch
