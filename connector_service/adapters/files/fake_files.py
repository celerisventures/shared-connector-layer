"""In-memory Drive files for fake mode (B13)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from connector_service.core.credentials import OAuthCredential
from connector_service.core.drive import DriveDownload, DriveFile, DriveFilePage, DriveUpload
from connector_service.core.errors import ConnectorError
from connector_service.ports.file_service import FileService


class FakeFiles(FileService):
    def __init__(self) -> None:
        self._meta: dict[str, DriveFile] = {}
        self._bytes: dict[str, bytes] = {}
        sample = DriveFile(
            id="FAKE-F1",
            name="notes.txt",
            mime_type="text/plain",
            size=5,
            parent_id=None,
            modified_at=datetime.now(timezone.utc),
            web_url="https://example.test/FAKE-F1",
        )
        self._meta[sample.id] = sample
        self._bytes[sample.id] = b"hello"

    async def list_files(
        self,
        credential: OAuthCredential,
        page_token: str | None = None,
        limit: int = 50,
        query: str | None = None,
        parent_id: str | None = None,
    ) -> DriveFilePage:
        items = list(self._meta.values())
        if parent_id:
            items = [f for f in items if f.parent_id == parent_id]
        if query:
            needle = query.lower()
            items = [f for f in items if needle in f.name.lower()]
        return DriveFilePage(items[:limit], None)

    async def get_file(self, credential: OAuthCredential, file_id: str) -> DriveFile:
        file = self._meta.get(file_id)
        if file is None:
            raise ConnectorError("NOT_FOUND", "File not found")
        return file

    async def download(self, credential: OAuthCredential, file_id: str) -> DriveDownload:
        file = await self.get_file(credential, file_id)
        return DriveDownload(file.id, file.name, file.mime_type, self._bytes[file_id])

    async def upload(self, credential: OAuthCredential, draft: DriveUpload) -> DriveFile:
        file_id = f"FAKE-F-{uuid4().hex[:8]}"
        file = DriveFile(
            id=file_id,
            name=draft.name,
            mime_type=draft.mime_type,
            size=len(draft.content),
            parent_id=draft.parent_id,
            modified_at=datetime.now(timezone.utc),
            web_url=f"https://example.test/{file_id}",
        )
        self._meta[file_id] = file
        self._bytes[file_id] = draft.content
        return file

    async def delete(self, credential: OAuthCredential, file_id: str) -> None:
        if file_id not in self._meta:
            raise ConnectorError("NOT_FOUND", "File not found")
        del self._meta[file_id]
        self._bytes.pop(file_id, None)
