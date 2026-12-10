"""The actions each connector offers.

Each tool registers its own in its own file (chat_actions.py, crm_actions.py,
email_actions.py) with `register_action`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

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


class ActionRegistry:
    def __init__(self) -> None:
        self._actions: dict[tuple[str, str], Action] = {}

    def register_action(
        self,
        connector: str,
        name: str,
        handler: Handler,
        required: list[str],
        writes: bool,
        *,
        needs_context: bool = False,
    ) -> None:
        if (connector, name) in self._actions:
            raise ValueError(f"Action '{name}' is already registered for '{connector}'")
        self._actions[(connector, name)] = Action(
            handler, tuple(required), writes, needs_context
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
