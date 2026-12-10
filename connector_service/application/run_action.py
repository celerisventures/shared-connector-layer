"""The steps for running one action on one connection."""

from __future__ import annotations

from typing import Any

from connector_service.application.actions import ActionRegistry
from connector_service.application.audit import audited
from connector_service.application.credentials import (
    get_credential,
    marking_refusals,
    usable,
)
from connector_service.application import idempotency as idem
from connector_service.config.registry import AdapterRegistry
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService


async def run_action(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    actions: ActionRegistry,
    use_fake: bool,
    scope: Scope,
    connection_id: str,
    action_name: str,
    payload: dict,
    idempotency_key: str | None = None,
    settings=None,
) -> Any:
    connection = await store.get_connection(scope, connection_id)
    if connection is None:
        raise ConnectorError("NOT_FOUND", "Connection not found")
    action = actions.get(connection.connector, action_name)

    # Audited from here: the action name is one we registered, not just what was typed.
    async with audited(store, scope, connection_id, action_name):
        usable(connection)
        missing = [name for name in action.required if payload.get(name) in (None, "")]
        if missing:
            raise ConnectorError("INVALID_INPUT", f"Missing: {', '.join(missing)}")

        key = None
        if action.writes:
            key = idem.require_key(idempotency_key)
            record = await store.reserve_idempotency(
                connection_id, action_name, key, idem.fingerprint(payload)
            )
            if record.state == "conflict":
                raise ConnectorError(
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency-Key was already used with a different request",
                )
            if record.state == "running":
                raise ConnectorError(
                    "REQUEST_IN_PROGRESS",
                    "This request is still running. Try again shortly",
                    retryable=True,
                )
            if record.state == "done":
                return record.result
            if record.state == "unknown":
                raise ConnectorError(
                    "OUTCOME_UNKNOWN",
                    "The previous attempt may have succeeded. Check before trying again",
                )
            # state == "new": run once below

        adapter = adapters.get(connection.connector, use_fake=use_fake)
        credential = await get_credential(
            store=store, secrets=secrets, oauth_adapters=oauth_adapters, connection=connection
        )
        try:
            async with marking_refusals(store, connection):
                if action.needs_context:
                    if settings is None:
                        raise ConnectorError("INTERNAL_ERROR", "Action context is not available")
                    context = (store, connection, settings, secrets, oauth_adapters)
                    result = await action.handler(adapter, credential, payload, context)
                else:
                    result = await action.handler(adapter, credential, payload)
        except ConnectorError as error:
            if key is not None and error.code == "OUTCOME_UNKNOWN":
                await idem.remember(store, connection_id, action_name, key, "unknown", None)
            raise

        if key is not None:
            await idem.remember(
                store, connection_id, action_name, key, "done", idem.as_result(result)
            )
        return result
