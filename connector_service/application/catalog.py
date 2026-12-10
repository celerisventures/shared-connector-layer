"""What can be connected, and what each connector can do, in the current mode."""

from __future__ import annotations

from connector_service.application.actions import ActionRegistry
from connector_service.config.registry import CONNECTORS, AdapterRegistry


def list_connectors(
    *,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    raw_adapters: AdapterRegistry,
    actions: ActionRegistry,
    use_fake: bool,
) -> list[dict]:
    def sign_in(connector: str) -> str:
        if use_fake:
            return "fake"  # POST /v1/connections/fake
        return "oauth" if oauth_adapters.has(connector, use_fake=False) else "key"

    return [
        {
            "id": connector,
            "type": kind,
            "auth": sign_in(connector),
            "passthrough": raw_adapters.has(connector, use_fake=use_fake),
            "actions": [
                {"name": name, "required": list(action.required), "writes": action.writes}
                for name, action in actions.for_connector(connector)
            ],
        }
        for connector, kind in CONNECTORS.items()
        if adapters.has(connector, use_fake=use_fake)
    ]
