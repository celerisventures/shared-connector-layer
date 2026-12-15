"""Metadata store held in memory, for tests. Everything is lost on restart."""

from __future__ import annotations

import copy
import threading
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from connector_service.core.chat import ChannelWatch
from connector_service.core.issues import IssueWatch
from connector_service.core.connections import Connection, IdempotencyRecord, Scope
from connector_service.core.messaging import MediaPointer
from connector_service.ports.metadata_store_service import MetadataStoreService

CONNECTION_STATUSES = ("connected", "needs_attention", "disconnected")
FINISHED_STATUSES = ("done", "unknown")
IDEMPOTENCY_LIFETIME = timedelta(hours=24)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MemoryMetadataStore(MetadataStoreService):
    def __init__(self, now: Callable[[], datetime] = _utc_now) -> None:
        self._now = now
        # Requests run on several threads, so check-then-write needs a lock.
        self._guard = threading.Lock()
        self._connections: dict[str, Connection] = {}
        self._states: dict[str, tuple[dict, datetime]] = {}
        self._secrets: dict[str, str] = {}
        self._locks: dict[str, tuple[str, datetime]] = {}
        self._audit: list[tuple] = []
        self._idempotency: dict[tuple[str, str, str], dict] = {}
        self._cursors: dict[tuple[str, str], str] = {}
        self._health_checked_at: dict[str, datetime] = {}
        self._watches: dict[tuple[str, str], ChannelWatch] = {}
        self._issue_watches: dict[str, IssueWatch] = {}
        self._media: dict[str, MediaPointer] = {}

    async def create_connection(
        self, scope: Scope, connector: str, account_label: str, reference: str | None = None,
        account_id: str | None = None,
    ) -> Connection:
        connection = Connection(
            uuid.uuid4().hex, scope, connector, "connected", account_label, self._now(), reference, account_id
        )
        self._connections[connection.id] = connection
        return connection

    async def get_connection(self, scope: Scope, connection_id: str) -> Connection | None:
        connection = self._connections.get(connection_id)
        return connection if connection and connection.scope == scope else None

    async def list_connections(self, scope: Scope) -> list[Connection]:
        mine = [c for c in list(self._connections.values()) if c.scope == scope]
        return sorted(mine, key=lambda c: c.created_at)

    async def find_connections(self, connector: str, account_id: str) -> list[Connection]:
        found = [
            c for c in list(self._connections.values())
            if c.connector == connector and c.account_id == account_id
        ]
        return sorted(found, key=lambda c: c.created_at)

    async def list_connections_needing_health(self, *, limit: int = 50) -> list[Connection]:
        candidates = [c for c in self._connections.values() if c.status != "disconnected"]
        never = datetime.min.replace(tzinfo=timezone.utc)

        def sort_key(connection: Connection):
            return self._health_checked_at.get(connection.id, never), connection.created_at

        return sorted(candidates, key=sort_key)[: max(0, limit)]

    async def mark_health_checked(self, connection_id: str) -> None:
        if connection_id in self._connections:
            self._health_checked_at[connection_id] = self._now()

    async def set_connection_status(
        self, connection_id: str, status: str, reason: str = "", account_id: str | None = None,
    ) -> None:
        if status not in CONNECTION_STATUSES:
            raise ValueError(f"Unknown connection status: {status}")
        with self._guard:
            if connection_id in self._connections:
                fields = {"status": status, "status_reason": reason}
                if account_id:
                    fields["account_id"] = account_id
                self._connections[connection_id] = replace(
                    self._connections[connection_id], **fields
                )

    async def save_oauth_state(self, state: str, data: dict, ttl_seconds: int) -> None:
        expires_at = self._now() + timedelta(seconds=ttl_seconds)
        self._states[state] = (copy.deepcopy(data), expires_at)

    async def consume_oauth_state(self, state: str) -> dict | None:
        data, expires_at = self._states.pop(state, (None, None))
        return data if expires_at and expires_at > self._now() else None

    async def put_secret(self, connection_id: str, sealed: str) -> None:
        self._secrets[connection_id] = sealed

    async def get_secret(self, connection_id: str) -> str | None:
        return self._secrets.get(connection_id)

    async def delete_secret(self, connection_id: str) -> None:
        self._secrets.pop(connection_id, None)

    async def acquire_lock(self, name: str, ttl_seconds: int) -> str | None:
        with self._guard:
            held = self._locks.get(name)
            if held and held[1] > self._now():
                return None
            token = uuid.uuid4().hex
            self._locks[name] = (token, self._now() + timedelta(seconds=ttl_seconds))
            return token

    async def release_lock(self, name: str, token: str) -> None:
        with self._guard:
            if self._locks.get(name, (None,))[0] == token:
                del self._locks[name]

    async def add_audit(self, scope: Scope, connection_id: str, action: str, outcome: str) -> None:
        self._audit.append((self._now(), scope, connection_id, action, outcome))

    async def reserve_idempotency(
        self, connection_id: str, action: str, key: str, fingerprint: str
    ) -> IdempotencyRecord:
        with self._guard:
            name = (connection_id, action, key)
            record = self._idempotency.get(name)
            if record is None or record["expires_at"] <= self._now():
                self._idempotency[name] = {
                    "fingerprint": fingerprint,
                    "state": "running",
                    "result": None,
                    "expires_at": self._now() + IDEMPOTENCY_LIFETIME,
                }
                return IdempotencyRecord("new")
            if record["fingerprint"] != fingerprint:
                return IdempotencyRecord("conflict")
            return IdempotencyRecord(record["state"], copy.deepcopy(record["result"]))

    async def finish_idempotency(
        self, connection_id: str, action: str, key: str, status: str, result: dict | None
    ) -> None:
        if status not in FINISHED_STATUSES:
            raise ValueError(f"Unknown idempotency status: {status}")
        with self._guard:
            record = self._idempotency.get((connection_id, action, key))
            if record:
                record.update(state=status, result=copy.deepcopy(result))

    async def get_cursor(self, connection_id: str, name: str) -> str | None:
        return self._cursors.get((connection_id, name))

    async def set_cursor(self, connection_id: str, name: str, value: str) -> None:
        self._cursors[(connection_id, name)] = value

    async def get_watch(self, tenant_id: str, target: str) -> ChannelWatch | None:
        return self._watches.get((tenant_id, target))

    async def find_watch_by_subscription(self, subscription_id: str) -> ChannelWatch | None:
        for watch in self._watches.values():
            if watch.subscription_id == subscription_id:
                return watch
        return None

    async def save_watch(self, watch: ChannelWatch) -> None:
        self._watches[(watch.tenant_id, watch.target)] = watch

    async def delete_watch(self, tenant_id: str, target: str) -> None:
        self._watches.pop((tenant_id, target), None)

    async def list_watches(self) -> list[ChannelWatch]:
        return list(self._watches.values())

    async def get_issue_watch(self, connection_id: str) -> IssueWatch | None:
        return self._issue_watches.get(connection_id)

    async def find_issue_watches(self, webhook_id: str, site_host: str) -> list[IssueWatch]:
        return [
            w for w in list(self._issue_watches.values())
            if (w.webhook_id, w.site_host) == (webhook_id, site_host)
        ]

    async def save_issue_watch(self, watch: IssueWatch) -> None:
        self._issue_watches[watch.connection_id] = watch

    async def delete_issue_watch(self, connection_id: str) -> None:
        self._issue_watches.pop(connection_id, None)

    async def list_issue_watches(self) -> list[IssueWatch]:
        return list(self._issue_watches.values())

    async def save_media_pointer(self, pointer: MediaPointer) -> None:
        self._media[pointer.id] = pointer

    async def get_media_pointer(self, pointer_id: str) -> MediaPointer | None:
        pointer = self._media.get(pointer_id)
        if pointer is None:
            return None
        if pointer.expires_at <= self._now():
            self._media.pop(pointer_id, None)
            return None
        return pointer
