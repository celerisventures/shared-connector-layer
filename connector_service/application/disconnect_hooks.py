"""Per-connector cleanup before a disconnect deletes credentials."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

DisconnectHook = Callable[..., Awaitable[None]]

_hooks: dict[str, DisconnectHook] = {}


def register_disconnect_hook(connector: str, hook: DisconnectHook) -> None:
    _hooks[connector] = hook


def hook_for(connector: str) -> DisconnectHook | None:
    return _hooks.get(connector)


async def run_disconnect_hook(connector: str, **kwargs: Any):
    hook = _hooks.get(connector)
    if hook is None:
        return None
    return await hook(**kwargs)
