"""Who did what to which connection. Only an action name and an outcome: never content."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService

log = logging.getLogger("connector_service")


async def record(
    store: MetadataStoreService, scope: Scope, connection_id: str, action: str, outcome: str
) -> None:
    try:
        await store.add_audit(scope, connection_id, action, outcome)
    except Exception as error:
        # What was done stays done: a sent message must not be reported as failed.
        log.error("Audit entry for %s not written: %s", action, type(error).__name__)


@asynccontextmanager
async def audited(store: MetadataStoreService, scope: Scope, connection_id: str, action: str):
    """Records "ok" or the error code of whatever runs inside."""
    try:
        yield
    except ConnectorError as error:
        await record(store, scope, connection_id, action, error.code)
        raise
    except Exception:
        await record(store, scope, connection_id, action, "INTERNAL_ERROR")
        raise
    await record(store, scope, connection_id, action, "ok")
