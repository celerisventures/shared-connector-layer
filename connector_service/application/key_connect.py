"""Connecting an account with an API key (catalog auth "key").

The key is checked with the provider before anything is stored, so a typo
fails here rather than in the middle of a workflow run.
"""

from __future__ import annotations

from connector_service.application.audit import record
from connector_service.application.catalog import is_bridge
from connector_service.application.connections import public_view
from connector_service.config.registry import CONNECTORS, AdapterRegistry
from connector_service.core.connections import Scope
from connector_service.core.credentials import KeyCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

NAMES = {"anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Gemini"}
MIN_KEY, MAX_KEY = 8, 512


def uses_key(connector: str, *, adapters, oauth_adapters, bridge_adapters) -> bool:
    return (
        connector in CONNECTORS
        and adapters.has(connector, use_fake=False)
        and not oauth_adapters.has(connector, use_fake=False)
        and not is_bridge(connector, bridge_adapters, use_fake=False)
    )


def check_key(value) -> str:
    if not isinstance(value, str):
        raise ConnectorError("INVALID_INPUT", "Missing: apiKey")
    key = value.strip()
    if not MIN_KEY <= len(key) <= MAX_KEY or any(ch.isspace() for ch in key):
        raise ConnectorError("INVALID_INPUT", "apiKey does not look like an API key")
    return key


async def create_key_connection(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    bridge_adapters: AdapterRegistry,
    use_fake: bool,
    scope: Scope,
    connector: str,
    api_key: str,
    reference: str | None = None,
) -> dict:
    if use_fake:
        raise ConnectorError("NOT_FOUND", "Use /v1/connections/fake while fake mode is on")
    if not uses_key(
        connector, adapters=adapters, oauth_adapters=oauth_adapters, bridge_adapters=bridge_adapters
    ):
        raise ConnectorError("NOT_FOUND", f"Connector '{connector}' does not connect with a key")
    key = check_key(api_key)
    credential = KeyCredential({"api_key": key})
    adapter = adapters.get(connector, use_fake=False)
    name = NAMES.get(connector, connector)
    try:
        await adapter.list_models(credential)
    except ConnectorError as error:
        if error.code in ("NEEDS_RECONNECT", "FORBIDDEN"):
            raise ConnectorError("INVALID_INPUT", f"{name} refused this API key") from None
        raise
    connection = await store.create_connection(
        scope, connector, f"{name} key …{key[-4:]}", reference=reference
    )
    await secrets.save(connection.id, credential)
    await record(store, scope, connection.id, "connect", "ok")
    return public_view(connection)
