from __future__ import annotations

from abc import ABC, abstractmethod
from typing import NamedTuple


class StartedPairing(NamedTuple):
    login_id: str
    code: str
    step_id: str = ""
    txn_id: str = ""


class FinishedPairing(NamedTuple):
    """connected carries the bridge login id. pending means the code is still on screen."""

    status: str
    user_login_id: str = ""


class BridgeLoginService(ABC):
    """Pair, check, and log out one bridge login. No management room."""

    @abstractmethod
    async def start_pairing(self, phone: str) -> StartedPairing:
        """Returns the process id, the code to show, and the step that must be waited on."""

    @abstractmethod
    async def wait_for_pairing(self, login_id: str, step_id: str, txn_id: str) -> FinishedPairing:
        """One wait on the code step. The session request must not block on this."""

    @abstractmethod
    async def login_status(self, login_id: str) -> str:
        """connected, pending, or logged_out."""

    @abstractmethod
    async def logout(self, login_id: str) -> None: ...
