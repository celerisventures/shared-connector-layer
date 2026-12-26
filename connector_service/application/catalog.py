"""What can be connected, and what each connector can do, in the current mode."""

from __future__ import annotations

from connector_service.application.actions import Action, ActionRegistry
from connector_service.application.schemas import derive_types, referenced_types
from connector_service.config.registry import CONNECTORS, AdapterRegistry


# `returns` values that describe a result without naming a `core/` dataclass.
PLAIN_RETURNS = {
    "null": {"type": "null"},  # the action returns nothing
    "object": {"type": "object"},  # an object whose fields are not described
}


def _output_json(action: Action) -> dict:
    """What the action returns, as a reference into the catalog's `types`."""
    one = PLAIN_RETURNS.get(action.returns) or {"type": "object", "ref": action.returns}
    return {"type": "list", "of": one} if action.returns_many else one


def _action_json(name: str, action: Action) -> dict:
    out = {
        "name": name,
        "required": list(action.required),
        "writes": action.writes,
    }
    # `input` and `output` are left out where the action has not declared them:
    # an empty `input` would read as "takes nothing" rather than "not said yet",
    # and a guessed `output` would be worse than none.
    #
    # A list, not an object: the order an action declares its fields in is the
    # order a form shows them, and JSON object keys do not keep an order
    # (Flask's jsonify sorts them).
    if action.fields is not None:
        out["input"] = [{"name": field.name, **field.as_json()} for field in action.fields]
    if action.returns:
        out["output"] = _output_json(action)
    return out


def types_for(connectors: list[dict]) -> dict[str, dict]:
    """The result types these connectors reach, and the types inside those.

    Only what is reachable, so a caller is not handed the whole of `core/`.
    """
    known = derive_types()
    roots = []
    for connector in connectors:
        for action in connector["actions"]:
            output = action.get("output")
            if not output:
                continue
            inner = output.get("of", output)
            if inner.get("ref"):
                roots.append(inner["ref"])
    return referenced_types(roots, known)


def is_bridge(connector: str, bridge_adapters: AdapterRegistry, *, use_fake: bool) -> bool:
    """True when this mode has a bridge login adapter. The catalog still says fake."""
    return bridge_adapters.has(connector, use_fake=use_fake)


def list_connectors(
    *,
    adapters: AdapterRegistry,
    oauth_adapters: AdapterRegistry,
    raw_adapters: AdapterRegistry,
    actions: ActionRegistry,
    use_fake: bool,
    bridge_adapters: AdapterRegistry | None = None,
) -> list[dict]:
    def sign_in(connector: str) -> str:
        if use_fake:
            return "fake"  # POST /v1/connections/fake
        if bridge_adapters is not None and bridge_adapters.has(connector, use_fake=False):
            return "bridge"
        return "oauth" if oauth_adapters.has(connector, use_fake=False) else "key"

    return [
        {
            "id": connector,
            "type": kind,
            "auth": sign_in(connector),
            "passthrough": raw_adapters.has(connector, use_fake=use_fake),
            "actions": [
                _action_json(name, action) for name, action in actions.for_connector(connector)
            ],
        }
        for connector, kind in CONNECTORS.items()
        if adapters.has(connector, use_fake=use_fake)
    ]
