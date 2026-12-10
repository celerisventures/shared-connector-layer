"""Queues a `test.ping` for one of a product's connections. The worker delivers it.

    python -m connector_service.devtools.send_test_event voicelink <connectionId>
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from connector_service.application.events import publish_event
from connector_service.config.settings import load_settings
from connector_service.config.wiring import build_services
from connector_service.core.connections import Scope


async def send(product: str, connection_id: str) -> None:
    settings = load_settings()
    store, _secrets, queue = build_services(settings)
    connection = await store.get_connection(Scope(product), connection_id)
    if connection is None:
        sys.exit(f"{product} has no connection {connection_id}")
    event_id = await publish_event(
        queue=queue, settings=settings, connection=connection,
        event_type="test.ping", key=uuid.uuid4().hex, data={},
    )
    print(f"Queued {event_id}" if event_id else f"No webhook is set up for {product}")


if __name__ == "__main__":
    asyncio.run(send(sys.argv[1], sys.argv[2]))
