import base64

import pytest

from connector_service.config.settings import load_settings

KEY = base64.b64encode(b"k" * 32).decode()
URI = "mongodb+srv://user:s3cret-password@cluster.example.net/"
_HASH = "ab" * 32


class StubClient:
    """Stands in for pymongo.MongoClient."""

    def __init__(self, uri, **options):
        self.uri, self.options, self.indexes, self.opened = uri, options, [], []

    def __getitem__(self, name):
        self.opened.append(name)
        client = self

        class Collection:
            def create_index(self, *args, **kwargs):
                client.indexes.append(args)

        class Database:
            def __getitem__(self, _):
                return Collection()

        return Database()


def settings(**env):
    base = {"APP_ENV": "test", "PRODUCTS": f"voicelink:{_HASH}", "MONGODB_URI": URI, "TOKEN_ENCRYPTION_KEY": KEY}
    return load_settings({**base, **env})


def build(config, client_factory=StubClient):
    from connector_service.config.wiring import build_services

    return build_services(config, client_factory=client_factory)


def test_builds_an_atlas_store_encrypted_secrets_and_task_queue():
    from connector_service.adapters.metadata_store.atlas_metadata_store import AtlasMetadataStore
    from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
        EncryptedSecretResolver,
    )
    from connector_service.adapters.task_queue.atlas_task_queue import AtlasTaskQueue

    made = []

    def factory(uri, **options):
        made.append(StubClient(uri, **options))
        return made[0]

    store, secrets, queue = build(settings(MONGODB_DB="my_db"), factory)
    assert isinstance(store, AtlasMetadataStore)
    assert isinstance(secrets, EncryptedSecretResolver)
    assert isinstance(queue, AtlasTaskQueue)
    assert made[0].opened == ["my_db"]
    assert made[0].indexes  # indexes are made at startup


@pytest.mark.parametrize("name", ["MONGODB_URI", "TOKEN_ENCRYPTION_KEY"])
def test_refuses_to_start_without_a_needed_setting(name):
    with pytest.raises(RuntimeError, match=name):
        build(settings(**{name: ""}))


def test_database_failure_does_not_show_the_connection_string():
    def broken(uri, **options):
        raise ValueError(f"cannot use {uri}")

    with pytest.raises(RuntimeError, match="MongoDB") as caught:
        build(settings(), broken)
    assert "s3cret" not in str(caught.value)
    assert caught.value.__suppress_context__  # so the traceback doesn't show it either
