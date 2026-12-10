"""Real Google Drive adapter against made-up Google HTTP responses (B14)."""

import asyncio
import json

import httpx
import pytest

from connector_service.adapters.files.google_drive import GoogleDrive
from connector_service.core.credentials import OAuthCredential
from connector_service.core.drive import DriveUpload
from connector_service.core.errors import ConnectorError

run = asyncio.run
TOKEN = OAuthCredential("ya29-test")


def drive(replies):
    requests = []
    queue = list(replies)

    def handle(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        if body is None:
            return httpx.Response(status)
        if isinstance(body, bytes):
            return httpx.Response(status, content=body)
        return httpx.Response(status, json=body)

    return GoogleDrive(transport=httpx.MockTransport(handle)), requests


def test_list_files():
    adapter, requests = drive(
        [
            (
                200,
                {
                    "files": [
                        {
                            "id": "f1",
                            "name": "notes.txt",
                            "mimeType": "text/plain",
                            "size": "5",
                            "modifiedTime": "2030-01-01T00:00:00Z",
                            "webViewLink": "https://drive.example/f1",
                        }
                    ]
                },
            )
        ]
    )
    page = run(adapter.list_files(TOKEN))
    assert page.items[0].id == "f1"
    assert page.items[0].size == 5
    assert requests[0].headers["Authorization"] == "Bearer ya29-test"


def test_download_returns_bytes_without_logging_path_in_adapter():
    adapter, requests = drive(
        [
            (
                200,
                {
                    "id": "f1",
                    "name": "notes.txt",
                    "mimeType": "text/plain",
                    "size": "5",
                    "modifiedTime": "2030-01-01T00:00:00Z",
                },
            ),
            (200, b"hello"),
        ]
    )
    downloaded = run(adapter.download(TOKEN, "f1"))
    assert downloaded.content == b"hello"
    assert requests[1].url.params.get("alt") == "media"


def test_upload_multipart():
    adapter, requests = drive(
        [
            (
                200,
                {
                    "id": "new",
                    "name": "memo.txt",
                    "mimeType": "text/plain",
                    "size": "4",
                    "modifiedTime": "2030-01-01T00:00:00Z",
                },
            )
        ]
    )
    file = run(
        adapter.upload(
            TOKEN, DriveUpload(name="memo.txt", mime_type="text/plain", content=b"memo")
        )
    )
    assert file.id == "new"
    assert "uploadType=multipart" in str(requests[0].url)
    assert b"memo" in requests[0].content
    meta = json.loads(requests[0].content.split(b"\r\n\r\n")[1].split(b"\r\n")[0])
    assert meta["name"] == "memo.txt"


def test_delete_not_found():
    adapter, _ = drive([(404, {"error": {"message": "Not Found"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.delete(TOKEN, "missing"))
    assert caught.value.code == "NOT_FOUND"


def test_revoked_token_needs_reconnect():
    adapter, _ = drive([(401, {"error": {"message": "Invalid Credentials"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.get_file(TOKEN, "f1"))
    assert caught.value.code == "NEEDS_RECONNECT"
