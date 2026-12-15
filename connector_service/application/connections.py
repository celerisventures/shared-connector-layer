"""Listing connections, and making fake ones."""

from __future__ import annotations

from connector_service.application.audit import record
from connector_service.config.registry import AdapterRegistry
from connector_service.core.connections import Connection, Scope
from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService


def public_view(connection: Connection) -> dict:
    """What a product sees. The scope is its own, so it is left out."""
    return {
        "id": connection.id,
        "connector": connection.connector,
        "status": connection.status,
        "account_label": connection.account_label,
        "created_at": connection.created_at,
        "reference": connection.reference,
    }


async def list_connections(store: MetadataStoreService, scope: Scope) -> list[dict]:
    return [public_view(c) for c in await store.list_connections(scope)]


async def create_fake_connection(
    *,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    adapters: AdapterRegistry,
    scope: Scope,
    connector: str,
) -> dict:
    adapters.get(connector, use_fake=True)  # NOT_FOUND if there is no fake for it
    # Teams watches need a tenant account_id and an OAuth-shaped credential.
    if connector == "teams":
        connection = await store.create_connection(
            scope, connector, f"Fake {connector} (made-up data)", account_id="fake-tenant"
        )
        await secrets.save(
            connection.id, OAuthCredential("fake-teams-token", account_id="fake-tenant")
        )
    elif connector == "whatsapp":
        connection = await store.create_connection(
            scope, connector, "919800000000", account_id="fake-login"
        )
        await secrets.save(
            connection.id, OAuthCredential("fake-whatsapp-token", account_id="fake-login")
        )
    elif connector == "jira":
        # Issue links are built from the label, which for Jira is the site's host.
        connection = await store.create_connection(
            scope, connector, "fake.atlassian.net", account_id="fake-site"
        )
        await secrets.save(
            connection.id,
            OAuthCredential(
                "fake-jira-token",
                instance_url="https://api.atlassian.com/ex/jira/fake-site",
                account_id="fake-site",
            ),
        )
    else:
        connection = await store.create_connection(
            scope, connector, f"Fake {connector} (made-up data)"
        )
        await secrets.save(connection.id, KeyCredential({"fake": "true"}))
    await record(store, scope, connection.id, "connect", "ok")
    return public_view(connection)
