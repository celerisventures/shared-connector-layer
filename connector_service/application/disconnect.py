"""Revoke a connection's credential at the provider, then forget it."""

from __future__ import annotations

import asyncio
import logging

from connector_service.application.audit import record
from connector_service.application.credentials import LOCK_SECONDS, wait_for_lock
from connector_service.application.disconnect_hooks import run_disconnect_hook
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Connection, Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

log = logging.getLogger("connector_service")

REVOKE_TIMEOUT_SECONDS = 20


async def _token_is_shared(
    store: MetadataStoreService,
    secrets: SecretResolverService,
    connection: Connection,
    credential: OAuthCredential,
) -> bool:
    """Whether another live connection of this product holds the same token.

    Other products can't be seen from here.
    """
    for other in await store.list_connections(connection.scope):
        if (
            other.id == connection.id
            or other.connector != connection.connector
            or other.status == "disconnected"
        ):
            continue
        try:
            theirs = await secrets.get(other.id)
        except ConnectorError:
            continue
        if isinstance(theirs, OAuthCredential) and theirs.access_token == credential.access_token:
            return True
    return False


async def _revoke(
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    connection: Connection,
) -> tuple[bool | None, str]:
    """(revoked, audit outcome). None means there was nothing to revoke."""
    try:
        try:
            credential = await secrets.get(connection.id)
        except ConnectorError as error:
            if error.code == "NEEDS_RECONNECT":  # nothing is stored
                return None, "ok"
            raise
        if not isinstance(credential, OAuthCredential):
            return None, "ok"
        if await _token_is_shared(store, secrets, connection, credential):
            return None, "ok"
        try:
            # Real even in fake mode: a real token must not be left live.
            oauth = oauth_adapters.get(connection.connector, use_fake=False)
        except ConnectorError as error:
            if error.code == "NOT_FOUND":  # no sign-in for this connector
                return None, "ok"
            raise
        await asyncio.wait_for(oauth.revoke(credential), REVOKE_TIMEOUT_SECONDS)
        return True, "ok"
    except Exception as error:
        code = error.code if isinstance(error, ConnectorError) else "PROVIDER_ERROR"
        log.error("Revoke failed for %s: %s", connection.connector, type(error).__name__)
        return False, code


async def disconnect(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    scope: Scope,
    connection_id: str,
    settings: Settings | None = None,
    adapters: AdapterRegistry | None = None,
) -> dict:
    if await store.get_connection(scope, connection_id) is None:
        raise ConnectorError("NOT_FOUND", "Connection not found")

    # One disconnect at a time per product, or two connections sharing a token
    # would each leave it for the other. The refresh lock stops a refresh
    # saving a credential after it was deleted.
    held = []
    try:
        for name in (f"disconnect:{scope.product_id}", f"refresh:{connection_id}"):
            held.append((name, await wait_for_lock(store, name, LOCK_SECONDS)))
        connection = await store.get_connection(scope, connection_id)
        revoked = None
        if connection.status != "disconnected":
            # Per-connector cleanup while the refresh lock is held; hooks must use
            # secrets.get, not get_credential (which would wait on this lock).
            credential = None
            try:
                loaded = await secrets.get(connection_id)
                if isinstance(loaded, OAuthCredential):
                    credential = loaded
            except ConnectorError:
                credential = None
            hook_result = None
            if settings is not None and adapters is not None:
                hook_result = await run_disconnect_hook(
                    connection.connector,
                    store=store,
                    secrets=secrets,
                    settings=settings,
                    adapters=adapters,
                    connection=connection,
                    credential=credential,
                    oauth_adapters=oauth_adapters,
                )
            revoked, outcome = await _revoke(store, secrets, oauth_adapters, connection)
            if hook_result is False:
                revoked = False
                if outcome == "ok":
                    outcome = "PROVIDER_ERROR"
            elif hook_result is True and revoked is None:
                revoked = True
            await secrets.delete(connection_id)
            await store.set_connection_status(connection_id, "disconnected", "asked by product")
            await record(store, scope, connection_id, "disconnect", outcome)
        return {"id": connection_id, "status": "disconnected", "revoked": revoked}
    finally:
        for name, token in reversed(held):
            await store.release_lock(name, token)
