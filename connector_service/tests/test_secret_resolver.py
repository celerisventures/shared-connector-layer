import asyncio
import base64
from datetime import datetime, timezone

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
KEY = base64.b64encode(bytes(range(32))).decode()
OTHER_KEY = base64.b64encode(bytes(range(32, 64))).decode()
OAUTH = OAuthCredential(
    access_token="xoxb-access-token",
    refresh_token="xoxe-refresh-token",
    expires_at=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
    scopes=("chat:write", "users:read"),
)


@pytest.fixture
def store():
    return MemoryMetadataStore()


def resolver(store, key=KEY):
    from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
        EncryptedSecretResolver,
    )

    return EncryptedSecretResolver(store, key)


@pytest.mark.parametrize(
    "credential",
    [
        OAUTH,
        OAuthCredential(access_token="only-access"),
        KeyCredential({"api_key": "k-123"}),
        OAuthCredential(access_token="sf-a", instance_url="https://acme.my.salesforce.com"),
    ],
    ids=["oauth", "oauth without refresh", "key", "oauth with instance_url"],
)
def test_what_is_saved_comes_back(store, credential):
    run(resolver(store).save("c1", credential))
    assert run(resolver(store).get("c1")) == credential


def test_stored_value_holds_no_token_text(store):
    run(resolver(store).save("c1", OAUTH))
    sealed = run(store.get_secret("c1"))
    assert sealed.startswith("v1:")
    raw = base64.b64decode(sealed[3:])
    for secret in ("xoxb-access-token", "xoxe-refresh-token", "access_token", "chat:write"):
        assert secret not in sealed
        assert secret.encode() not in raw


def test_saving_the_same_value_twice_looks_different(store):
    run(resolver(store).save("c1", OAUTH))
    first = run(store.get_secret("c1"))
    run(resolver(store).save("c1", OAUTH))
    assert run(store.get_secret("c1")) != first


def assert_cannot_open(secrets, connection_id):
    with pytest.raises(ConnectorError) as caught:
        run(secrets.get(connection_id))
    assert caught.value.code == "INTERNAL_ERROR"
    assert "xoxb" not in caught.value.message


def test_cannot_be_opened_under_another_connection_id(store):
    run(resolver(store).save("c1", OAUTH))
    run(store.put_secret("c2", run(store.get_secret("c1"))))
    assert_cannot_open(resolver(store), "c2")


def test_cannot_be_opened_with_another_key(store):
    run(resolver(store).save("c1", OAUTH))
    assert_cannot_open(resolver(store, OTHER_KEY), "c1")


@pytest.mark.parametrize("damaged", ["", "plain text", "v2:AAAA", "v1:", "v1:not base64!", "v1:AAAA"])
def test_damaged_value_is_refused(store, damaged):
    run(store.put_secret("c1", damaged))
    assert_cannot_open(resolver(store), "c1")


def test_missing_credential_needs_reconnect(store):
    run(resolver(store).save("c1", OAUTH))
    run(resolver(store).delete("c1"))
    with pytest.raises(ConnectorError) as caught:
        run(resolver(store).get("c1"))
    assert caught.value.code == "NEEDS_RECONNECT"


@pytest.mark.parametrize(
    "bad", ["", "short", "not base64 at all!!", base64.b64encode(b"x" * 16).decode()]
)
def test_key_must_be_32_bytes_of_base64_and_is_never_echoed(store, bad):
    with pytest.raises(RuntimeError, match="TOKEN_ENCRYPTION_KEY") as caught:
        resolver(store, bad)
    if bad:
        assert bad not in str(caught.value)
