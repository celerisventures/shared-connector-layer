"""Metadata store in MongoDB Atlas.

pymongo blocks, so every call runs in a thread. Expiry is always checked in the
query: the TTL indexes only tidy up, and they run late.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from connector_service.adapters.metadata_store.memory_metadata_store import (
    CONNECTION_STATUSES,
    FINISHED_STATUSES,
    IDEMPOTENCY_LIFETIME,
)
from connector_service.core.chat import ChannelWatch, Watcher
from connector_service.core.connections import Connection, IdempotencyRecord, Scope
from connector_service.core.issues import IssueWatch
from connector_service.core.messaging import MediaPointer
from connector_service.ports.metadata_store_service import MetadataStoreService

COLLECTIONS = (
    "connections", "oauth_states", "secrets", "locks", "audit", "idempotency", "cursors",
    "channel_watches", "issue_watches", "media_pointers",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _key(*parts: str) -> str:
    return json.dumps(parts)


def _connection(doc: dict) -> Connection:
    scope = Scope(doc["product_id"])
    return Connection(
        doc["_id"], scope, doc["connector"], doc["status"], doc["account_label"],
        _aware(doc["created_at"]), doc.get("reference"), doc.get("account_id"),
        doc.get("status_reason") or "",
    )


def _scope_fields(scope: Scope) -> dict:
    return {"product_id": scope.product_id}


class AtlasMetadataStore(MetadataStoreService):
    def __init__(self, database: Database, now: Callable[[], datetime] = _utc_now) -> None:
        self._db = database
        self._now = now

    def ensure_indexes(self) -> None:
        """Call once at startup."""
        self._db["connections"].create_index([("product_id", 1)])
        self._db["channel_watches"].create_index([("subscription_id", 1)])
        self._db["issue_watches"].create_index([("webhook_id", 1)])
        for name in ("oauth_states", "locks", "idempotency", "media_pointers"):
            self._db[name].create_index("expires_at", expireAfterSeconds=0)

    async def create_connection(
        self, scope: Scope, connector: str, account_label: str, reference: str | None = None,
        account_id: str | None = None,
    ) -> Connection:
        now = self._now()
        # MongoDB keeps milliseconds; match it so a later read is equal.
        now = now.replace(microsecond=now.microsecond // 1000 * 1000)
        doc = {
            "_id": uuid.uuid4().hex,
            **_scope_fields(scope),
            "connector": connector,
            "status": "connected",
            "account_label": account_label,
            "created_at": now,
            "reference": reference,
            "account_id": account_id,
        }
        await asyncio.to_thread(self._db["connections"].insert_one, doc)
        return _connection(doc)

    async def get_connection(self, scope: Scope, connection_id: str) -> Connection | None:
        doc = await asyncio.to_thread(
            self._db["connections"].find_one, {"_id": connection_id, **_scope_fields(scope)}
        )
        return _connection(doc) if doc else None

    async def list_connections(self, scope: Scope) -> list[Connection]:
        def find() -> list[dict]:
            return list(self._db["connections"].find(_scope_fields(scope)).sort("created_at", 1))

        return [_connection(doc) for doc in await asyncio.to_thread(find)]

    async def find_connections(self, connector: str, account_id: str) -> list[Connection]:
        def find() -> list[dict]:
            wanted = {"connector": connector, "account_id": account_id}
            return list(self._db["connections"].find(wanted).sort("created_at", 1))

        return [_connection(doc) for doc in await asyncio.to_thread(find)]

    async def list_connections_needing_health(self, *, limit: int = 50) -> list[Connection]:
        def find() -> list[dict]:
            return list(
                self._db["connections"]
                .find({"status": {"$ne": "disconnected"}})
                .sort([("last_health_check_at", 1), ("created_at", 1)])
                .limit(max(0, limit))
            )

        return [_connection(doc) for doc in await asyncio.to_thread(find)]

    async def mark_health_checked(self, connection_id: str) -> None:
        await asyncio.to_thread(
            self._db["connections"].update_one,
            {"_id": connection_id},
            {"$set": {"last_health_check_at": self._now()}},
        )

    async def set_connection_status(
        self, connection_id: str, status: str, reason: str = "", account_id: str | None = None,
    ) -> None:
        if status not in CONNECTION_STATUSES:
            raise ValueError(f"Unknown connection status: {status}")
        fields = {"status": status, "status_reason": reason}
        if account_id:
            fields["account_id"] = account_id
        await asyncio.to_thread(
            self._db["connections"].update_one,
            {"_id": connection_id},
            {"$set": fields},
        )

    async def save_oauth_state(self, state: str, data: dict, ttl_seconds: int) -> None:
        doc = {"data": data, "expires_at": self._now() + timedelta(seconds=ttl_seconds)}
        await asyncio.to_thread(
            self._db["oauth_states"].replace_one, {"_id": state}, doc, upsert=True
        )

    async def consume_oauth_state(self, state: str) -> dict | None:
        # Find and delete in one step, so two callbacks can't both use it.
        doc = await asyncio.to_thread(
            self._db["oauth_states"].find_one_and_delete,
            {"_id": state, "expires_at": {"$gt": self._now()}},
        )
        return doc["data"] if doc else None

    async def put_secret(self, connection_id: str, sealed: str) -> None:
        await asyncio.to_thread(
            self._db["secrets"].replace_one, {"_id": connection_id}, {"sealed": sealed}, upsert=True
        )

    async def get_secret(self, connection_id: str) -> str | None:
        doc = await asyncio.to_thread(self._db["secrets"].find_one, {"_id": connection_id})
        return doc["sealed"] if doc else None

    async def delete_secret(self, connection_id: str) -> None:
        await asyncio.to_thread(self._db["secrets"].delete_one, {"_id": connection_id})

    async def acquire_lock(self, name: str, ttl_seconds: int) -> str | None:
        token = uuid.uuid4().hex
        now = self._now()
        try:
            # Takes an expired lock or creates a missing one. A held lock matches
            # nothing, so the upsert tries to insert the same _id and is refused.
            await asyncio.to_thread(
                self._db["locks"].update_one,
                {"_id": name, "expires_at": {"$lte": now}},
                {"$set": {"token": token, "expires_at": now + timedelta(seconds=ttl_seconds)}},
                upsert=True,
            )
        except DuplicateKeyError:
            return None
        return token

    async def release_lock(self, name: str, token: str) -> None:
        await asyncio.to_thread(self._db["locks"].delete_one, {"_id": name, "token": token})

    async def add_audit(self, scope: Scope, connection_id: str, action: str, outcome: str) -> None:
        await asyncio.to_thread(
            self._db["audit"].insert_one,
            {
                "at": self._now(),
                **_scope_fields(scope),
                "connection_id": connection_id,
                "action": action,
                "outcome": outcome,
            },
        )

    async def reserve_idempotency(
        self, connection_id: str, action: str, key: str, fingerprint: str
    ) -> IdempotencyRecord:
        record_id = _key(connection_id, action, key)

        def reserve() -> IdempotencyRecord:
            records = self._db["idempotency"]
            while True:
                now = self._now()
                records.delete_one({"_id": record_id, "expires_at": {"$lte": now}})
                try:
                    records.insert_one(
                        {
                            "_id": record_id,
                            "fingerprint": fingerprint,
                            "state": "running",
                            "result": None,
                            "expires_at": now + IDEMPOTENCY_LIFETIME,
                        }
                    )
                    return IdempotencyRecord("new")
                except DuplicateKeyError:
                    doc = records.find_one({"_id": record_id})
                if doc is None:  # removed in between; try again
                    continue
                if doc["fingerprint"] != fingerprint:
                    return IdempotencyRecord("conflict")
                return IdempotencyRecord(doc["state"], doc["result"])

        return await asyncio.to_thread(reserve)

    async def finish_idempotency(
        self, connection_id: str, action: str, key: str, status: str, result: dict | None
    ) -> None:
        if status not in FINISHED_STATUSES:
            raise ValueError(f"Unknown idempotency status: {status}")
        await asyncio.to_thread(
            self._db["idempotency"].update_one,
            {"_id": _key(connection_id, action, key)},
            {"$set": {"state": status, "result": result}},
        )

    async def get_cursor(self, connection_id: str, name: str) -> str | None:
        doc = await asyncio.to_thread(
            self._db["cursors"].find_one, {"_id": _key(connection_id, name)}
        )
        return doc["value"] if doc else None

    async def set_cursor(self, connection_id: str, name: str, value: str) -> None:
        await asyncio.to_thread(
            self._db["cursors"].replace_one,
            {"_id": _key(connection_id, name)},
            {"value": value},
            upsert=True,
        )

    def _watch(self, doc: dict) -> ChannelWatch:
        watchers = tuple(
            Watcher(w["product_id"], w["connection_id"], w["user_id"])
            for w in doc.get("watchers") or []
        )
        return ChannelWatch(
            doc["tenant_id"],
            doc["target"],
            doc["subscription_id"],
            _aware(doc["expires_at"]),
            doc["owner_connection_id"],
            watchers,
        )

    async def get_watch(self, tenant_id: str, target: str) -> ChannelWatch | None:
        doc = await asyncio.to_thread(
            self._db["channel_watches"].find_one, {"_id": _key(tenant_id, target)}
        )
        return self._watch(doc) if doc else None

    async def find_watch_by_subscription(self, subscription_id: str) -> ChannelWatch | None:
        doc = await asyncio.to_thread(
            self._db["channel_watches"].find_one, {"subscription_id": subscription_id}
        )
        return self._watch(doc) if doc else None

    async def save_watch(self, watch: ChannelWatch) -> None:
        doc = {
            "_id": _key(watch.tenant_id, watch.target),
            "tenant_id": watch.tenant_id,
            "target": watch.target,
            "subscription_id": watch.subscription_id,
            "expires_at": watch.expires_at,
            "owner_connection_id": watch.owner_connection_id,
            "watchers": [
                {
                    "product_id": w.product_id,
                    "connection_id": w.connection_id,
                    "user_id": w.user_id,
                }
                for w in watch.watchers
            ],
        }
        await asyncio.to_thread(
            self._db["channel_watches"].replace_one, {"_id": doc["_id"]}, doc, upsert=True
        )

    async def delete_watch(self, tenant_id: str, target: str) -> None:
        await asyncio.to_thread(
            self._db["channel_watches"].delete_one, {"_id": _key(tenant_id, target)}
        )

    async def list_watches(self) -> list[ChannelWatch]:
        def find() -> list[dict]:
            return list(self._db["channel_watches"].find())

        return [self._watch(doc) for doc in await asyncio.to_thread(find)]

    def _issue_watch(self, doc: dict) -> IssueWatch:
        return IssueWatch(
            doc["_id"], doc["product_id"], doc["site_id"], doc["site_host"], doc["user_id"],
            doc["webhook_id"], tuple(doc["projects"]), _aware(doc["expires_at"]),
        )

    async def get_issue_watch(self, connection_id: str) -> IssueWatch | None:
        doc = await asyncio.to_thread(self._db["issue_watches"].find_one, {"_id": connection_id})
        return self._issue_watch(doc) if doc else None

    async def _find_issue_watches(self, query: dict) -> list[IssueWatch]:
        def find() -> list[dict]:
            return list(self._db["issue_watches"].find(query))

        return [self._issue_watch(doc) for doc in await asyncio.to_thread(find)]

    async def find_issue_watches(self, webhook_id: str, site_host: str) -> list[IssueWatch]:
        return await self._find_issue_watches({"webhook_id": webhook_id, "site_host": site_host})

    async def save_issue_watch(self, watch: IssueWatch) -> None:
        doc = {
            "_id": watch.connection_id,
            "product_id": watch.product_id,
            "site_id": watch.site_id,
            "site_host": watch.site_host,
            "user_id": watch.user_id,
            "webhook_id": watch.webhook_id,
            "projects": list(watch.projects),
            "expires_at": watch.expires_at,
        }
        await asyncio.to_thread(
            self._db["issue_watches"].replace_one, {"_id": doc["_id"]}, doc, upsert=True
        )

    async def delete_issue_watch(self, connection_id: str) -> None:
        await asyncio.to_thread(self._db["issue_watches"].delete_one, {"_id": connection_id})

    async def list_issue_watches(self) -> list[IssueWatch]:
        return await self._find_issue_watches({})

    async def save_media_pointer(self, pointer: MediaPointer) -> None:
        doc = {
            "_id": pointer.id,
            "connection_id": pointer.connection_id,
            "mxc": pointer.mxc,
            "mime_type": pointer.mime_type,
            "filename": pointer.filename,
            "expires_at": pointer.expires_at,
        }
        await asyncio.to_thread(
            self._db["media_pointers"].replace_one, {"_id": pointer.id}, doc, True
        )

    async def get_media_pointer(self, pointer_id: str) -> MediaPointer | None:
        doc = await asyncio.to_thread(self._db["media_pointers"].find_one, {"_id": pointer_id})
        if not doc:
            return None
        expires_at = _aware(doc["expires_at"])
        if expires_at <= self._now():
            await asyncio.to_thread(self._db["media_pointers"].delete_one, {"_id": pointer_id})
            return None
        return MediaPointer(
            doc["_id"], doc["connection_id"], doc["mxc"], doc["mime_type"],
            doc["filename"], expires_at,
        )
