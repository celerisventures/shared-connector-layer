from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.chat import ChannelWatch
from connector_service.core.connections import Connection, IdempotencyRecord, Scope
from connector_service.core.issues import IssueWatch
from connector_service.core.messaging import MediaPointer


class MetadataStoreService(ABC):
    """Everything the service remembers, apart from queued jobs."""

    @abstractmethod
    async def create_connection(
        self, scope: Scope, connector: str, account_label: str, reference: str | None = None,
        account_id: str | None = None,
    ) -> Connection: ...

    @abstractmethod
    async def get_connection(self, scope: Scope, connection_id: str) -> Connection | None:
        """None unless product, tenant, owner type and owner all match."""

    @abstractmethod
    async def list_connections(self, scope: Scope) -> list[Connection]: ...

    @abstractmethod
    async def find_connections(self, connector: str, account_id: str) -> list[Connection]:
        """Every product's, oldest first. Only for routing an incoming provider event."""

    @abstractmethod
    async def list_connections_needing_health(self, *, limit: int = 50) -> list[Connection]:
        """Non-disconnected connections, least-recently health-checked first (B10)."""

    @abstractmethod
    async def mark_health_checked(self, connection_id: str) -> None:
        """Record that a proactive health check ran for this connection."""

    @abstractmethod
    async def set_connection_status(
        self, connection_id: str, status: str, reason: str = "", account_id: str | None = None,
    ) -> None: ...

    @abstractmethod
    async def save_oauth_state(self, state: str, data: dict, ttl_seconds: int) -> None: ...

    @abstractmethod
    async def consume_oauth_state(self, state: str) -> dict | None:
        """Works once only."""

    @abstractmethod
    async def put_secret(self, connection_id: str, sealed: str) -> None: ...

    @abstractmethod
    async def get_secret(self, connection_id: str) -> str | None: ...

    @abstractmethod
    async def delete_secret(self, connection_id: str) -> None: ...

    @abstractmethod
    async def acquire_lock(self, name: str, ttl_seconds: int) -> str | None:
        """A lock token, or None while someone else holds it."""

    @abstractmethod
    async def release_lock(self, name: str, token: str) -> None: ...

    @abstractmethod
    async def add_audit(self, scope: Scope, connection_id: str, action: str, outcome: str) -> None: ...

    @abstractmethod
    async def reserve_idempotency(
        self, connection_id: str, action: str, key: str, fingerprint: str
    ) -> IdempotencyRecord: ...

    @abstractmethod
    async def finish_idempotency(
        self, connection_id: str, action: str, key: str, status: str, result: dict | None
    ) -> None: ...

    @abstractmethod
    async def get_cursor(self, connection_id: str, name: str) -> str | None: ...

    @abstractmethod
    async def set_cursor(self, connection_id: str, name: str, value: str) -> None: ...

    @abstractmethod
    async def get_watch(self, tenant_id: str, target: str) -> ChannelWatch | None: ...

    @abstractmethod
    async def find_watch_by_subscription(self, subscription_id: str) -> ChannelWatch | None: ...

    @abstractmethod
    async def save_watch(self, watch: ChannelWatch) -> None: ...

    @abstractmethod
    async def delete_watch(self, tenant_id: str, target: str) -> None: ...

    @abstractmethod
    async def list_watches(self) -> list[ChannelWatch]: ...

    @abstractmethod
    async def get_issue_watch(self, connection_id: str) -> IssueWatch | None: ...

    @abstractmethod
    async def find_issue_watches(self, webhook_id: str, site_host: str) -> list[IssueWatch]:
        """Webhook ids repeat across sites, so the site is needed too."""

    @abstractmethod
    async def save_issue_watch(self, watch: IssueWatch) -> None:
        """One per connection."""

    @abstractmethod
    async def delete_issue_watch(self, connection_id: str) -> None: ...

    @abstractmethod
    async def list_issue_watches(self) -> list[IssueWatch]: ...

    @abstractmethod
    async def save_media_pointer(self, pointer: MediaPointer) -> None:
        """A homeserver pointer for one connection. Not the file bytes."""

    @abstractmethod
    async def get_media_pointer(self, pointer_id: str) -> MediaPointer | None:
        """None when missing. An expired row is deleted and returned as None."""
