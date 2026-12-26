"""The actions each connector offers.

Each tool registers its own in its own file (chat_actions.py, crm_actions.py,
email_actions.py) with `register_action`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from connector_service.application.fields import Field
from connector_service.core.errors import ConnectorError

# handler(adapter, credential, payload) -> data for the reply
# or with needs_context: handler(adapter, credential, payload, context)
Handler = Callable[..., Awaitable[Any]]


@dataclass(frozen=True)
class Action:
    handler: Handler
    required: tuple[str, ...]
    writes: bool
    needs_context: bool = False
    # What the caller fills in, and the `core/` dataclass the result is.
    # Both feed the catalog; `returns` is resolved against `schemas.derive_types()`.
    # None where the action has not described its inputs; an empty tuple where
    # it takes none. The catalog keeps the two apart.
    fields: tuple[Field, ...] | None = None
    returns: str | None = None
    returns_many: bool = False  # the result is a list of `returns`, not one


class ActionRegistry:
    def __init__(self) -> None:
        self._actions: dict[tuple[str, str], Action] = {}

    def register_action(
        self,
        connector: str,
        name: str,
        handler: Handler,
        writes: bool,
        required: list[str] | None = None,
        *,
        needs_context: bool = False,
        fields: list[Field] | None = None,
        returns: str | None = None,
        returns_many: bool = False,
    ) -> None:
        """Register one action.

        Give `fields` and the required names come from them, so the catalog and
        what `run_action` enforces are the same list. `required` on its own is
        for an action whose inputs are not described yet.
        """
        if (connector, name) in self._actions:
            raise ValueError(f"Action '{name}' is already registered for '{connector}'")

        declared = None if fields is None else tuple(fields)
        if declared is not None:
            from_fields = [f.name for f in declared if f.required]
            if required is not None and sorted(required) != sorted(from_fields):
                raise ValueError(
                    f"Action '{name}' on '{connector}': required={sorted(required)} does not "
                    f"match the fields marked required={sorted(from_fields)}"
                )
            names = [f.name for f in declared]
            if len(names) != len(set(names)):
                raise ValueError(f"Action '{name}' on '{connector}': duplicate field name")
            needed = tuple(from_fields)
        else:
            needed = tuple(required or ())

        if returns_many and not returns:
            raise ValueError(f"Action '{name}' on '{connector}': returns_many needs returns")

        self._actions[(connector, name)] = Action(
            handler, needed, writes, needs_context, declared, returns, returns_many
        )

    def get(self, connector: str, name: str) -> Action:
        action = self._actions.get((connector, name))
        if action is None:
            raise ConnectorError("NOT_FOUND", "Unknown action for this connection")
        return action

    def for_connector(self, connector: str) -> list[tuple[str, Action]]:
        """(name, action), in the order they were registered."""
        return [(name, a) for (owner, name), a in self._actions.items() if owner == connector]


actions = ActionRegistry()
register_action = actions.register_action
