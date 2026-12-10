"""A ready-to-use credential for a connection, refreshed first if it is due."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from connector_service.config.registry import AdapterRegistry
from connector_service.core.connections import Connection
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

REFRESH_EARLY = timedelta(seconds=60)
LOCK_SECONDS = 30
# Shorter than the lock, so a result is only ever saved while the lock is ours.
REFRESH_TIMEOUT_SECONDS = 20
WAIT_STEP_SECONDS = 0.1
MAX_WAITS = 250


def _due(credential: Credential) -> bool:
    return (
        isinstance(credential, OAuthCredential)
        and credential.expires_at is not None
        and credential.expires_at - datetime.now(timezone.utc) <= REFRESH_EARLY
    )


async def _needs_reconnect(store: MetadataStoreService, connection_id: str, reason: str) -> None:
    await store.set_connection_status(connection_id, "needs_attention", reason)


def usable(connection: Connection) -> None:
    if connection.status != "connected":
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect this account before using it")


@asynccontextmanager
async def marking_refusals(store: MetadataStoreService, connection: Connection):
    """A provider refusing the credential means the account needs connecting again."""
    try:
        yield
    except ConnectorError as error:
        if error.code == "NEEDS_RECONNECT":
            current = await store.get_connection(connection.scope, connection.id)
            if current and current.status == "connected":  # not disconnected meanwhile
                await _needs_reconnect(store, connection.id, "refused by provider")
        raise


async def wait_for_lock(store: MetadataStoreService, name: str, ttl_seconds: int) -> str:
    for _ in range(MAX_WAITS):
        token = await store.acquire_lock(name, ttl_seconds)
        if token:
            return token
        await asyncio.sleep(WAIT_STEP_SECONDS)  # someone else holds it
    raise ConnectorError("PROVIDER_ERROR", "The account is busy. Try again", retryable=True)


async def get_credential(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    connection: Connection,
) -> Credential:
    credential = await secrets.get(connection.id)
    if not _due(credential):
        return credential

    lock = f"refresh:{connection.id}"
    token = await wait_for_lock(store, lock, LOCK_SECONDS)

    try:
        # Whoever held the lock before us may have refreshed, or found it can't be done.
        current = await store.get_connection(connection.scope, connection.id)
        if current is None or current.status != "connected":
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect this account before using it")
        credential = await secrets.get(connection.id)
        if not _due(credential):
            return credential
        if not credential.refresh_token:
            await _needs_reconnect(store, connection.id, "expired with no refresh token")
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect this account before using it")

        oauth = oauth_adapters.get(connection.connector, use_fake=False)
        try:
            new = await asyncio.wait_for(oauth.refresh(credential), REFRESH_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise ConnectorError(
                "PROVIDER_ERROR", "Signing in again took too long", retryable=True
            ) from None
        except ConnectorError as error:
            if error.code == "NEEDS_RECONNECT":
                await _needs_reconnect(store, connection.id, "refresh refused")
            raise
        # Providers often leave out what has not changed.
        new = replace(
            new,
            refresh_token=new.refresh_token or credential.refresh_token,
            scopes=new.scopes or credential.scopes,
        )
        await secrets.save(connection.id, new)
        return new
    finally:
        await store.release_lock(lock, token)
