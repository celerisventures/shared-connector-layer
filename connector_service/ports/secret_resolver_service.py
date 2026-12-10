from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import Credential


class SecretResolverService(ABC):
    """Keeps each connection's credential encrypted."""

    @abstractmethod
    async def save(self, connection_id: str, credential: Credential) -> None: ...

    @abstractmethod
    async def get(self, connection_id: str) -> Credential: ...

    @abstractmethod
    async def delete(self, connection_id: str) -> None: ...
