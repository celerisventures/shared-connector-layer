"""Proactive connection health checks (B10)."""

from __future__ import annotations

from connector_service.application.credentials import get_credential, marking_refusals
from connector_service.config.registry import AdapterRegistry
from connector_service.core.connections import Scope
from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService

HEALTH_CHECK_JOB = "connections.healthCheck"


async def _probe(
    connector: str,
    credential,
    *,
    use_fake: bool,
    login_id: str | None = None,
    bridge_login=None,
) -> None:
    """Light vendor call that surfaces revoked tokens as NEEDS_RECONNECT."""
    if use_fake or isinstance(credential, KeyCredential):
        return
    if not isinstance(credential, OAuthCredential):
        return
    if connector == "whatsapp":
        if credential.access_token == "fake-whatsapp-token":
            return
        service = bridge_login
        if service is None:
            from connector_service.config.registry import bridge_adapters

            service = bridge_adapters.get("whatsapp", use_fake=False)
        status = await service.login_status(login_id or credential.account_id or "")
        if status == "logged_out":
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect WhatsApp")
        return status == "connected"
    token = credential.access_token
    if connector == "slack":
        from connector_service.adapters.chat.slack_api import call_slack

        await call_slack("auth.test", token=token)
        return
    if connector == "gmail":
        from connector_service.adapters.email.gmail_api import call_gmail

        await call_gmail("users/me/profile", token=token)
        return
    if connector == "outlook":
        from connector_service.adapters.email.outlook_api import call_graph

        await call_graph("GET", "me", token=token, params={"$select": "id"})
        return
    if connector == "teams":
        from connector_service.adapters.email.outlook_api import call_graph

        await call_graph("GET", "me", token=token, params={"$select": "id"})
        return
    if connector == "jira":
        from connector_service.adapters.issues.jira_api import call_jira

        await call_jira("GET", "myself", credential=credential)
        return
    if connector == "hubspot":
        from connector_service.adapters.crm.hubspot_api import call_crm

        await call_crm("GET", "/crm/v3/objects/contacts", token=token, params={"limit": 1})
        return
    if connector == "salesforce":
        if not credential.instance_url:
            return
        from connector_service.adapters.crm import salesforce_api as sf

        response = await sf.send(
            "GET",
            f"{credential.instance_url.rstrip('/')}/services/oauth2/userinfo",
            token=token,
        )
        if response.status_code == 401:
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect Salesforce")
        if response.status_code == 429:
            from connector_service.core.rate_limit import rate_limited

            raise rate_limited("Salesforce is limiting requests. Try again shortly", response)
        if response.status_code >= 400:
            raise ConnectorError("PROVIDER_ERROR", "Salesforce health check failed", retryable=True)
        return
    # Unknown / not-yet-real connectors: refresh path in get_credential is enough.


async def check_connection(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    product_id: str,
    connection_id: str,
    use_fake: bool,
    bridge_login=None,
) -> None:
    """Mark revoked accounts needs_attention without a user-triggered action."""
    connection = await store.get_connection(Scope(product_id), connection_id)
    if connection is None or connection.status == "disconnected":
        return
    try:
        async with marking_refusals(store, connection):
            credential = await get_credential(
                store=store,
                secrets=secrets,
                oauth_adapters=oauth_adapters,
                connection=connection,
            )
            linked = await _probe(
                connection.connector,
                credential,
                use_fake=use_fake,
                login_id=connection.account_id,
                bridge_login=bridge_login,
            )
            if linked and connection.status == "needs_attention":
                await store.set_connection_status(connection.id, "connected", "")
    except ConnectorError as error:
        # Transient limits / provider blips: leave status; revoked already marked.
        if error.code in ("RATE_LIMITED", "PROVIDER_ERROR") and error.retryable:
            return
        if error.code == "NEEDS_RECONNECT":
            return
        raise
    finally:
        await store.mark_health_checked(connection_id)


async def health_sweep(*, store: MetadataStoreService, queue: TaskQueueService, batch: int) -> None:
    """Queue health checks for the accounts checked longest ago."""
    for connection in await store.list_connections_needing_health(limit=batch):
        await queue.enqueue(
            HEALTH_CHECK_JOB,
            {"product_id": connection.scope.product_id, "connection_id": connection.id},
            dedupe_key=f"health:{connection.id}",
        )
