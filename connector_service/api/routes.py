"""Shared /v1 product routes: connectors, connections, and the run-action shell.

Per-service endpoints live under ``api.<domain>.routes``.
"""

from __future__ import annotations

import json

from flask import Blueprint, g, request

from connector_service.api.auth import authenticate, read_scope
from connector_service.api.responses import ok
from connector_service.application.actions import ActionRegistry
from connector_service.application.bridge_login import start_bridge_session
from connector_service.application.catalog import is_bridge, list_connectors, types_for
from connector_service.application.connections import create_fake_connection, list_connections
from connector_service.application.disconnect import disconnect
from connector_service.application.key_connect import create_key_connection
from connector_service.application.oauth_flow import start_session
from connector_service.application.passthrough import run_passthrough
from connector_service.application.run_action import run_action
from connector_service.config.registry import AdapterRegistry
from connector_service.config.registry import bridge_adapters as default_bridge_adapters
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService


def _json_object() -> dict:
    raw = request.get_data()
    if not raw.strip():
        return {}
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise ConnectorError("INVALID_INPUT", "The body must be a JSON object")
    return body


def v1_blueprint(
    settings: Settings,
    *,
    store: MetadataStoreService | None,
    secrets: SecretResolverService | None,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    actions: ActionRegistry,
    raw_adapters: AdapterRegistry,
    bridge_adapters: AdapterRegistry = default_bridge_adapters,
) -> Blueprint:
    v1 = Blueprint("v1", __name__, url_prefix="/v1")

    @v1.before_request
    def check_caller():
        authenticate(request, settings)
        g.scope = read_scope(request, settings)

    def services() -> tuple[MetadataStoreService, SecretResolverService]:
        if store is None or secrets is None:
            raise RuntimeError("No metadata store or secret resolver is set up")
        return store, secrets

    @v1.get("/connectors")
    def connectors():
        listing = list_connectors(
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            raw_adapters=raw_adapters,
            actions=actions,
            use_fake=settings.use_fake_adapters,
            bridge_adapters=bridge_adapters,
        )
        # `types` describes every result an action returns, so a caller can
        # offer the fields of an earlier step without a second request.
        return ok({"connectors": listing, "types": types_for(listing)})

    @v1.delete("/connections/<connection_id>")
    async def delete_connection(connection_id: str):
        metadata, resolver = services()
        return ok(
            await disconnect(
                store=metadata,
                secrets=resolver,
                oauth_adapters=oauth_adapters,
                scope=g.scope,
                connection_id=connection_id,
                settings=settings,
                adapters=adapters,
            )
        )

    @v1.get("/connections/<connection_id>/raw/<path:path>")
    async def raw(connection_id: str, path: str):
        metadata, resolver = services()
        result = await run_passthrough(
            store=metadata,
            secrets=resolver,
            oauth_adapters=oauth_adapters,
            raw_adapters=raw_adapters,
            use_fake=settings.use_fake_adapters,
            scope=g.scope,
            connection_id=connection_id,
            path=path,
            params=request.args.to_dict(),
        )
        return ok(result)

    @v1.get("/connections")
    async def connections():
        metadata, _ = services()
        return ok({"connections": await list_connections(metadata, g.scope)})

    @v1.post("/connections/session")
    async def session():
        metadata, resolver = services()
        body = _json_object()
        for name in ("connector", "returnUrl"):
            if not isinstance(body.get(name), str) or not body[name]:
                raise ConnectorError("INVALID_INPUT", f"Missing: {name}")
        reference = body.get("reference")
        if reference is not None and not (isinstance(reference, str) and 0 < len(reference) <= 128):
            raise ConnectorError("INVALID_INPUT", "reference must be a string of 1 to 128 characters")
        site_url = body.get("siteUrl")
        if site_url is not None and not (
            isinstance(site_url, str) and site_url.startswith("https://") and len(site_url) <= 255
        ):
            raise ConnectorError("INVALID_INPUT", "siteUrl must be an https:// address")
        if is_bridge(body["connector"], bridge_adapters, use_fake=settings.use_fake_adapters):
            paired = await start_bridge_session(
                settings=settings,
                store=metadata,
                secrets=resolver,
                bridge_adapters=bridge_adapters,
                scope=g.scope,
                connector=body["connector"],
                return_url=body["returnUrl"],
                phone=body.get("phone"),
                reference=reference,
            )
            return ok(paired)
        connect_url = await start_session(
            settings=settings,
            store=metadata,
            oauth_adapters=oauth_adapters,
            scope=g.scope,
            connector=body["connector"],
            return_url=body["returnUrl"],
            reference=reference,
            site_url=site_url,
        )
        return ok({"connectUrl": connect_url})

    @v1.post("/connections/fake")
    async def fake_connection():
        if not settings.use_fake_adapters:
            raise ConnectorError("NOT_FOUND", "Not found")
        metadata, resolver = services()
        connector = _json_object().get("connector")
        if not isinstance(connector, str) or not connector:
            raise ConnectorError("INVALID_INPUT", "Missing: connector")
        return ok(
            await create_fake_connection(
                store=metadata,
                secrets=resolver,
                adapters=adapters,
                scope=g.scope,
                connector=connector,
            )
        )

    @v1.post("/connections/key")
    async def key_connection():
        metadata, resolver = services()
        body = _json_object()
        connector = body.get("connector")
        if not isinstance(connector, str) or not connector:
            raise ConnectorError("INVALID_INPUT", "Missing: connector")
        reference = body.get("reference")
        if reference is not None and not (isinstance(reference, str) and 0 < len(reference) <= 128):
            raise ConnectorError("INVALID_INPUT", "reference must be a string of 1 to 128 characters")
        return ok(
            await create_key_connection(
                store=metadata,
                secrets=resolver,
                adapters=adapters,
                oauth_adapters=oauth_adapters,
                bridge_adapters=bridge_adapters,
                use_fake=settings.use_fake_adapters,
                scope=g.scope,
                connector=connector,
                api_key=body.get("apiKey"),
                reference=reference,
            )
        )

    @v1.post("/connections/<connection_id>/actions/<action_name>")
    async def action(connection_id: str, action_name: str):
        metadata, resolver = services()
        result = await run_action(
            store=metadata,
            secrets=resolver,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            actions=actions,
            use_fake=settings.use_fake_adapters,
            scope=g.scope,
            connection_id=connection_id,
            action_name=action_name,
            payload=_json_object(),
            idempotency_key=request.headers.get("Idempotency-Key"),
            settings=settings,
        )
        return ok(result)

    return v1
