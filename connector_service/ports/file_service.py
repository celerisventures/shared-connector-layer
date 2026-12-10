from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import OAuthCredential
from connector_service.core.drive import DriveDownload, DriveFile, DriveFilePage, DriveUpload


class FileService(ABC):
    """File / Drive provider (Google Drive, later OneDrive)."""

    @abstractmethod
    async def list_files(
        self,
        credential: OAuthCredential,
        page_token: str | None = None,
        limit: int = 50,
        query: str | None = None,
        parent_id: str | None = None,
    ) -> DriveFilePage: ...

    @abstractmethod
    async def get_file(self, credential: OAuthCredential, file_id: str) -> DriveFile: ...

    @abstractmethod
    async def download(self, credential: OAuthCredential, file_id: str) -> DriveDownload: ...

    @abstractmethod
    async def upload(self, credential: OAuthCredential, draft: DriveUpload) -> DriveFile: ...

    @abstractmethod
    async def delete(self, credential: OAuthCredential, file_id: str) -> None: ...
