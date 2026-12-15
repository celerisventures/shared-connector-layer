"""Pair one bridge login. The browser is not redirected."""

from __future__ import annotations

from connector_service.application.audit import record
from connector_service.application.catalog import is_bridge
from connector_service.application.credentials import LOCK_SECONDS, wait_for_lock
from connector_service.application.whatsapp_actions import phone_digits
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Connection, Scope
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.bridge_login_service import BridgeLoginService
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

# Not a secret. The bot token stays in the environment.
_REAL_TOKEN = "bridge-login"


async def start_bridge_session(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    bridge_adapters: AdapterRegistry,
    scope: Scope,
    connector: str,
    return_url: str,
    phone: object,
    reference: str | None = None,
) -> dict:
    if not is_bridge(connector, bridge_adapters, use_fake=settings.use_fake_adapters):
        raise ConnectorError("NOT_FOUND", f"Connector '{connector}' is not available")
    if return_url not in settings.allowed_return_urls:
        raise ConnectorError("INVALID_INPUT", "returnUrl is not on the allowed list")
    digits = phone_digits(phone, "phone")
    bridge = bridge_adapters.get(connector, use_fake=settings.use_fake_adapters)

    lock = f"connection:{scope.product_id}:{connector}:{digits}"
    token = await wait_for_lock(store, lock, LOCK_SECONDS)
    try:
        for existing in await store.list_connections(scope):
            if (
                existing.connector == connector
                and existing.account_label == digits
                and existing.status in ("connected", "needs_attention")
            ):
                raise ConnectorError("FORBIDDEN", "This number is already connecting or connected")
        started = await bridge.start_pairing(digits)
        connection = await store.create_connection(
            scope, connector, digits, reference, started.login_id
        )
        if not settings.use_fake_adapters:
            reason = "pairing"
            if started.step_id:
                reason = f"pairing|{started.step_id}|{started.txn_id}"
            await store.set_connection_status(connection.id, "needs_attention", reason)
        access_token = "fake-whatsapp-token" if settings.use_fake_adapters else _REAL_TOKEN
        try:
            await secrets.save(
                connection.id, OAuthCredential(access_token, account_id=started.login_id)
            )
        except Exception:
            await store.set_connection_status(connection.id, "disconnected", "credential not saved")
            raise
        await record(store, scope, connection.id, "connect", "ok")
        return {"connectionId": connection.id, "pairingCode": started.code}
    finally:
        await store.release_lock(lock, token)


_CODE_STEP = "fi.mau.whatsapp.login.code"


def pairing_step(connection: Connection) -> tuple[str, str] | None:
    """The code step still being waited on, if this row is an open pairing."""
    if connection.connector != "whatsapp" or connection.status != "needs_attention":
        return None
    reason = connection.status_reason or ""
    if reason == "pairing":
        return (_CODE_STEP, "")
    if not reason.startswith("pairing|"):
        return None
    parts = reason.split("|", 2)
    step = parts[1] if len(parts) > 1 and parts[1] else _CODE_STEP
    txn = parts[2] if len(parts) > 2 else ""
    return (step, txn)


async def finish_open_pairings(store: MetadataStoreService, bridge: BridgeLoginService) -> None:
    """When the phone has linked, store that login id and mark the row connected."""
    for connection in await store.list_connections_needing_health(limit=50):
        step = pairing_step(connection)
        if step is None or not connection.account_id:
            continue
        try:
            finished = await bridge.wait_for_pairing(connection.account_id, step[0], step[1])
        except ConnectorError:
            continue
        if finished.status == "connected":
            await store.set_connection_status(
                connection.id, "connected", "", finished.user_login_id
            )
        elif finished.status == "expired":
            await store.set_connection_status(connection.id, "disconnected", "pairing expired")
