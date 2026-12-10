"""Builds the store, secret resolver and task queue the running service uses."""

from __future__ import annotations

from collections.abc import Callable

from pymongo import MongoClient

from connector_service.adapters.metadata_store.atlas_metadata_store import AtlasMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.adapters.task_queue.atlas_task_queue import AtlasTaskQueue
from connector_service.config.settings import Settings


def build_services(
    settings: Settings, *, client_factory: Callable = MongoClient
) -> tuple[AtlasMetadataStore, EncryptedSecretResolver, AtlasTaskQueue]:
    for name, value in (
        ("MONGODB_URI", settings.mongodb_uri),
        ("TOKEN_ENCRYPTION_KEY", settings.token_encryption_key),
    ):
        if not value:
            raise RuntimeError(f"{name} must be set")
    try:
        client = client_factory(settings.mongodb_uri, serverSelectionTimeoutMS=10_000)
        database = client[settings.mongodb_db]
        store = AtlasMetadataStore(database)
        store.ensure_indexes()
        queue = AtlasTaskQueue(database)
        queue.ensure_indexes()
    except Exception as error:
        # `from None`: the original message can contain the connection string.
        raise RuntimeError(f"Could not set up MongoDB: {type(error).__name__}") from None
    return store, EncryptedSecretResolver(store, settings.token_encryption_key), queue
