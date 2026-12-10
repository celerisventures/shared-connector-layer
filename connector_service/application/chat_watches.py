"""Teams channel.watch / unwatch / watched and subscription ownership (T5/T8)."""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone

from connector_service.application.credentials import LOCK_SECONDS, get_credential, wait_for_lock
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.chat import ChannelWatch, Watcher
from connector_service.core.connections import Connection, Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.chat_watch_service import ChatWatchService
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

log = logging.getLogger("connector_service")

SUBSCRIPTION_MINUTES = 4200
REFRESH_WITHIN = timedelta(hours=24)
DUE_SOON = timedelta(minutes=1)


def client_state(secret: str, tenant_id: str, target: str) -> str:
    return hmac.new(
        secret.encode(), f"{tenant_id}|{target}".encode(), hashlib.sha256
    ).hexdigest()


def _expires_at(now: datetime | None = None) -> datetime:
    clock = now or datetime.now(timezone.utc)
    return clock + timedelta(minutes=SUBSCRIPTION_MINUTES)


def mark_watch_due(watch: ChannelWatch, now: datetime | None = None) -> ChannelWatch:
    """So the 600s sweep retries soon after a failed recreate/handover."""
    clock = now or datetime.now(timezone.utc)
    return ChannelWatch(
        watch.tenant_id,
        watch.target,
        watch.subscription_id,
        clock + DUE_SOON,
        watch.owner_connection_id,
        watch.watchers,
    )


def _notification_url(settings: Settings) -> str:
    base = settings.public_base_url.rstrip("/")
    if not base:
        raise ConnectorError("INTERNAL_ERROR", "PUBLIC_BASE_URL must be set for Teams watches")
    return f"{base}/v1/webhooks/teams"


def _tenant(connection: Connection, credential: OAuthCredential) -> str:
    tenant = connection.account_id or credential.account_id
    if not tenant:
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Teams so the tenant is known")
    return tenant


async def _subscribe_new(
    *,
    watch: ChatWatchService,
    credential,
    settings: Settings,
    tenant_id: str,
    target: str,
) -> tuple[str, datetime]:
    if len(settings.teams_webhook_secret) < 32:
        raise ConnectorError("INTERNAL_ERROR", "TEAMS_WEBHOOK_SECRET must be at least 32 characters")
    url = _notification_url(settings)
    state = client_state(settings.teams_webhook_secret, tenant_id, target)
    try:
        sub = await watch.subscribe(credential, target, url, state, _expires_at())
        return sub.id, sub.expires_at
    except ConnectorError as error:
        if error.message != "Already exists":
            raise
        team_id, channel_id = target.split("/", 1)
        resource_suffix = f"/channels/{channel_id}/messages"
        for item in await watch.list_subscriptions(credential):
            resource = str(item.get("resource") or "")
            if resource_suffix in resource or f"/teams/{team_id}/channels/{channel_id}/messages" in resource:
                await watch.unsubscribe(credential, str(item["id"]))
        sub = await watch.subscribe(credential, target, url, state, _expires_at())
        return sub.id, sub.expires_at


async def credential_for_connection(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    connection: Connection,
) -> OAuthCredential:
    """Refresh if due. Converts NEEDS_RECONNECT so a caller's marking_refusals is not blamed."""
    try:
        credential = await get_credential(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            connection=connection,
        )
    except ConnectorError as error:
        if error.code == "NEEDS_RECONNECT":
            raise ConnectorError(
                "PROVIDER_ERROR",
                "Could not refresh the other Teams account for this channel",
                retryable=True,
            ) from None
        raise
    if not isinstance(credential, OAuthCredential):
        raise ConnectorError(
            "PROVIDER_ERROR",
            "Could not refresh the other Teams account for this channel",
            retryable=True,
        )
    return credential


async def _handover_subscription(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry | None,
    settings: Settings,
    adapter: ChatWatchService,
    watch: ChannelWatch,
    remaining: tuple[Watcher, ...],
    leaving_credential: OAuthCredential | None,
) -> None:
    """Move ownership. Prefer new subscription success before dropping usable state.

    Graph often forbids duplicates, so delete-then-create may be required. On failure,
    keep remaining watchers, assign a new owner, and mark the watch due for retry.
    """
    new_owner = remaining[0]
    owner_connection = await store.get_connection(
        Scope(new_owner.product_id), new_owner.connection_id
    )
    if owner_connection is None or oauth_adapters is None:
        due = mark_watch_due(
            ChannelWatch(
                watch.tenant_id,
                watch.target,
                watch.subscription_id,
                watch.expires_at,
                new_owner.connection_id,
                remaining,
            )
        )
        await store.save_watch(due)
        return

    try:
        other = await credential_for_connection(
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            connection=owner_connection,
        )
        try:
            sub_id, expires = await _subscribe_new(
                watch=adapter,
                credential=other,
                settings=settings,
                tenant_id=watch.tenant_id,
                target=watch.target,
            )
        except ConnectorError:
            # Graph often blocks a second subscription on the same channel; drop
            # the old one then create. Failed create after that is retried via due.
            if leaving_credential is not None:
                try:
                    await adapter.unsubscribe(leaving_credential, watch.subscription_id)
                except Exception:
                    log.error("Teams unsubscribe of old subscription failed during handover")
            sub_id, expires = await _subscribe_new(
                watch=adapter,
                credential=other,
                settings=settings,
                tenant_id=watch.tenant_id,
                target=watch.target,
            )
        else:
            if leaving_credential is not None and watch.subscription_id != sub_id:
                try:
                    await adapter.unsubscribe(leaving_credential, watch.subscription_id)
                except Exception:
                    log.error("Teams unsubscribe of old subscription failed after handover")
        await store.save_watch(
            ChannelWatch(
                watch.tenant_id,
                watch.target,
                sub_id,
                expires,
                new_owner.connection_id,
                remaining,
            )
        )
    except Exception:
        log.error("Teams handover failed; marking watch due for retry")
        try:
            due = mark_watch_due(
                ChannelWatch(
                    watch.tenant_id,
                    watch.target,
                    watch.subscription_id,
                    watch.expires_at,
                    new_owner.connection_id,
                    remaining,
                )
            )
            await store.save_watch(due)
        except Exception:
            log.error("Teams could not mark watch due after handover failure")
            raise


async def watch_channel(
    *,
    store: MetadataStoreService,
    settings: Settings,
    connection: Connection,
    credential,
    adapter,
    target: str,
) -> dict:
    if not isinstance(adapter, ChatWatchService):
        raise ConnectorError("INTERNAL_ERROR", "This connector cannot watch channels")
    if not isinstance(credential, OAuthCredential):
        raise ConnectorError("NEEDS_RECONNECT", "Connect Teams to use this")
    tenant_id = _tenant(connection, credential)
    # Always prove this caller can read the channel (own token).
    await adapter.ensure_channel_access(credential, target)
    lock = f"teams-watch:{tenant_id}:{target}"
    token = await wait_for_lock(store, lock, LOCK_SECONDS)
    try:
        me = await adapter.me(credential)
        watcher = Watcher(connection.scope.product_id, connection.id, me.id)
        existing = await store.get_watch(tenant_id, target)
        if existing:
            watchers = tuple(w for w in existing.watchers if w.connection_id != connection.id)
            watchers = (*watchers, watcher)
            await store.save_watch(
                ChannelWatch(
                    existing.tenant_id,
                    existing.target,
                    existing.subscription_id,
                    existing.expires_at,
                    existing.owner_connection_id,
                    watchers,
                )
            )
            return {"target": target, "watching": True}
        sub_id, expires = await _subscribe_new(
            watch=adapter,
            credential=credential,
            settings=settings,
            tenant_id=tenant_id,
            target=target,
        )
        await store.save_watch(
            ChannelWatch(tenant_id, target, sub_id, expires, connection.id, (watcher,))
        )
        return {"target": target, "watching": True}
    finally:
        await store.release_lock(lock, token)


async def unwatch_channel(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    settings: Settings,
    connection: Connection,
    credential,
    adapter,
    target: str,
    oauth_adapters: AdapterRegistry | None = None,
) -> dict:
    if not isinstance(adapter, ChatWatchService):
        raise ConnectorError("INTERNAL_ERROR", "This connector cannot watch channels")
    if not isinstance(credential, OAuthCredential):
        raise ConnectorError("NEEDS_RECONNECT", "Connect Teams to use this")
    tenant_id = _tenant(connection, credential)
    lock = f"teams-watch:{tenant_id}:{target}"
    token = await wait_for_lock(store, lock, LOCK_SECONDS)
    try:
        existing = await store.get_watch(tenant_id, target)
        if existing is None:
            return {"target": target, "watching": False}
        remaining = tuple(w for w in existing.watchers if w.connection_id != connection.id)
        if not remaining:
            try:
                await adapter.unsubscribe(credential, existing.subscription_id)
            except ConnectorError:
                log.error("Teams unsubscribe failed on unwatch")
            await store.delete_watch(tenant_id, target)
            return {"target": target, "watching": False}
        if existing.owner_connection_id == connection.id:
            try:
                await _handover_subscription(
                    store=store,
                    secrets=secrets,
                    oauth_adapters=oauth_adapters,
                    settings=settings,
                    adapter=adapter,
                    watch=existing,
                    remaining=remaining,
                    leaving_credential=credential,
                )
            except Exception:
                # Unwatch must still succeed for the caller; sweep retries handover.
                log.error("Teams handover failed on unwatch; leaving watch due for retry")
                await store.save_watch(
                    mark_watch_due(
                        ChannelWatch(
                            existing.tenant_id,
                            existing.target,
                            existing.subscription_id,
                            existing.expires_at,
                            remaining[0].connection_id,
                            remaining,
                        )
                    )
                )
        else:
            await store.save_watch(
                ChannelWatch(
                    existing.tenant_id,
                    existing.target,
                    existing.subscription_id,
                    existing.expires_at,
                    existing.owner_connection_id,
                    remaining,
                )
            )
        return {"target": target, "watching": False}
    finally:
        await store.release_lock(lock, token)


async def list_watched(
    *, store: MetadataStoreService, connection: Connection, credential
) -> dict:
    if not isinstance(credential, OAuthCredential):
        raise ConnectorError("NEEDS_RECONNECT", "Connect Teams to use this")
    tenant_id = _tenant(connection, credential)
    targets = [
        watch.target
        for watch in await store.list_watches()
        if watch.tenant_id == tenant_id
        and any(w.connection_id == connection.id for w in watch.watchers)
    ]
    return {"channels": sorted(targets)}


async def remove_connection_from_watches(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    settings: Settings,
    adapters,
    connection: Connection,
    credential: OAuthCredential | None,
    oauth_adapters: AdapterRegistry | None = None,
) -> None:
    """Disconnect hook: drop this connection from every watch before tokens are deleted."""
    for watch in list(await store.list_watches()):
        if not any(w.connection_id == connection.id for w in watch.watchers):
            continue
        lock = f"teams-watch:{watch.tenant_id}:{watch.target}"
        token = await wait_for_lock(store, lock, LOCK_SECONDS)
        try:
            current = await store.get_watch(watch.tenant_id, watch.target)
            if current is None:
                continue
            remaining = tuple(w for w in current.watchers if w.connection_id != connection.id)
            try:
                adapter = adapters.get(connection.connector, use_fake=False)
            except ConnectorError:
                adapter = None
            if not remaining:
                if credential is not None and isinstance(adapter, ChatWatchService):
                    try:
                        await adapter.unsubscribe(credential, current.subscription_id)
                    except Exception:
                        log.error("Teams unsubscribe failed on disconnect")
                await store.delete_watch(current.tenant_id, current.target)
                continue
            if current.owner_connection_id == connection.id and isinstance(adapter, ChatWatchService):
                try:
                    await _handover_subscription(
                        store=store,
                        secrets=secrets,
                        oauth_adapters=oauth_adapters,
                        settings=settings,
                        adapter=adapter,
                        watch=current,
                        remaining=remaining,
                        leaving_credential=credential,
                    )
                except Exception:
                    # Disconnect must continue even if Graph handover fails.
                    log.error("Teams handover failed on disconnect; leaving watch due for retry")
                    try:
                        await store.save_watch(
                            mark_watch_due(
                                ChannelWatch(
                                    current.tenant_id,
                                    current.target,
                                    current.subscription_id,
                                    current.expires_at,
                                    remaining[0].connection_id,
                                    remaining,
                                )
                            )
                        )
                    except Exception:
                        log.error("Teams could not persist watch after failed disconnect handover")
            else:
                await store.save_watch(
                    ChannelWatch(
                        current.tenant_id,
                        current.target,
                        current.subscription_id,
                        current.expires_at,
                        current.owner_connection_id,
                        remaining,
                    )
                )
        finally:
            await store.release_lock(lock, token)
