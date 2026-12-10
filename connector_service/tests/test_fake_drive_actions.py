"""Drive actions in fake mode for gdrive (B13)."""

import base64
import hashlib

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.settings import load_settings

SECRET = "product-secret-for-tests"
HEADERS = {"Authorization": f"Bearer {SECRET}"}

WRITE_ACTIONS = {"drive.upload", "drive.delete"}


def make_client():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    return create_app(settings, store=store, secrets=secrets).test_client()


@pytest.fixture
def client():
    return make_client()


def connect(client):
    response = client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "gdrive"})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def run(client, action, payload=None):
    connection_id = connect(client)["id"]
    headers = dict(HEADERS)
    if action in WRITE_ACTIONS:
        headers["Idempotency-Key"] = f"key-{action}"
    return client.post(
        f"/v1/connections/{connection_id}/actions/{action}", headers=headers, json=payload or {}
    )


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def assert_error(response, status, code):
    assert (response.status_code, response.get_json()["error"]["code"]) == (status, code)


def test_fake_drive_connection(client):
    made = connect(client)
    assert made["connector"] == "gdrive"
    assert made["status"] == "connected"


def test_list_and_get_sample_file(client):
    page = data(run(client, "drive.list"))
    assert page["items"][0]["id"] == "FAKE-F1"
    got = data(run(client, "drive.get", {"fileId": "FAKE-F1"}))
    assert got["name"] == "notes.txt"


def test_download_returns_base64_not_raw_bytes(client):
    downloaded = data(run(client, "drive.download", {"fileId": "FAKE-F1"}))
    assert downloaded["contentBase64"] == base64.b64encode(b"hello").decode()
    assert "content" not in downloaded


def test_upload_file(client):
    uploaded = data(
        run(
            client,
            "drive.upload",
            {
                "name": "memo.txt",
                "mimeType": "text/plain",
                "contentBase64": base64.b64encode(b"memo body").decode(),
            },
        )
    )
    assert uploaded["id"].startswith("FAKE-F-")
    assert uploaded["name"] == "memo.txt"
    assert uploaded["size"] == 9


def test_delete_seeded_file(client):
    deleted = data(run(client, "drive.delete", {"fileId": "FAKE-F1"}))
    assert deleted["deleted"] is True


def test_missing_file_id_is_invalid(client):
    assert_error(run(client, "drive.get", {}), 400, "INVALID_INPUT")


def test_bad_base64_is_invalid(client):
    assert_error(
        run(
            client,
            "drive.upload",
            {"name": "x.txt", "mimeType": "text/plain", "contentBase64": "%%%"},
        ),
        400,
        "INVALID_INPUT",
    )


def test_gdrive_appears_in_catalog(client):
    listed = {
        entry["id"]: entry
        for entry in data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    }
    assert listed["gdrive"]["type"] == "files"
    assert listed["gdrive"]["auth"] == "fake"
    assert [a["name"] for a in listed["gdrive"]["actions"]] == [
        "drive.list",
        "drive.get",
        "drive.download",
        "drive.upload",
        "drive.delete",
    ]
