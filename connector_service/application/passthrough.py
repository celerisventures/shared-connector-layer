"""A read from the vendor's own API, for what the actions don't cover.

The one case where a vendor's answer reaches the caller (plan 3.1). Failures
still become our own errors.
"""

from __future__ import annotations

from connector_service.application.audit import audited
from connector_service.application.credentials import (
    get_credential,
    marking_refusals,
    usable,
)
from connector_service.config.registry import AdapterRegistry
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService


async def run_passthrough(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    raw_adapters: AdapterRegistry,
    use_fake: bool,
    scope: Scope,
    connection_id: str,
    path: str,
    params: dict[str, str],
) -> dict:
    connection = await store.get_connection(scope, connection_id)
    if connection is None:
        raise ConnectorError("NOT_FOUND", "Connection not found")
    raw = raw_adapters.get(connection.connector, use_fake=use_fake)

    # The audit entry never holds the path or the parameters: the caller wrote them.
    async with audited(store, scope, connection_id, "raw"):
        usable(connection)
        # Exact match only, so nothing the caller writes can change the address.
        if path not in raw.paths:
            raise ConnectorError("NOT_FOUND", "This path is not available")
        if "token" in params:
            raise ConnectorError("INVALID_INPUT", "token can't be supplied")
        credential = await get_credential(
            store=store, secrets=secrets, oauth_adapters=oauth_adapters, connection=connection
        )
        async with marking_refusals(store, connection):
            return await raw.get(credential, path, params)
