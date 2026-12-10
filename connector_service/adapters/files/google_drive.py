"""Google Drive adapter (B14). Connector key: gdrive. File bytes never go to logs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from connector_service.adapters.google_http import call_google, json_body, raise_for_google
from connector_service.core.credentials import OAuthCredential
from connector_service.core.drive import DriveDownload, DriveFile, DriveFilePage, DriveUpload
from connector_service.ports.file_service import FileService

API = "https://www.googleapis.com/drive/v3/"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3/"


def _parse_modified(value: str | None) -> datetime | None:
    if not value:
        return None
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _file(body: dict) -> DriveFile:
    parents = body.get("parents") or []
    parent_id = str(parents[0]) if parents else None
    size_raw = body.get("size")
    size = int(size_raw) if size_raw is not None and str(size_raw).isdigit() else None
    return DriveFile(
        id=str(body.get("id") or ""),
        name=str(body.get("name") or ""),
        mime_type=str(body.get("mimeType") or "application/octet-stream"),
        size=size,
        parent_id=parent_id,
        modified_at=_parse_modified(body.get("modifiedTime")),
        web_url=body.get("webViewLink"),
    )


class GoogleDrive(FileService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _meta(
        self,
        method: str,
        path: str,
        *,
        token: str,
        params: dict | None = None,
        json_payload: dict | None = None,
        writes: bool = False,
    ) -> dict:
        response = await call_google(
            API,
            method,
            path,
            token=token,
            params=params,
            json_body=json_payload,
            writes=writes,
            transport=self._transport,
        )
        raise_for_google(response, writes=writes, not_found="File not found")
        if response.status_code == 204:
            return {}
        return json_body(response)

    async def list_files(
        self,
        credential: OAuthCredential,
        page_token: str | None = None,
        limit: int = 50,
        query: str | None = None,
        parent_id: str | None = None,
    ) -> DriveFilePage:
        params: dict = {
            "pageSize": limit,
            "fields": "nextPageToken,files(id,name,mimeType,size,parents,modifiedTime,webViewLink)",
        }
        if page_token:
            params["pageToken"] = page_token
        if parent_id:
            safe_parent = parent_id.replace("\\", "\\\\").replace("'", "\\'")
            params["q"] = f"'{safe_parent}' in parents and trashed = false"
        elif query:
            safe = query.replace("\\", "\\\\").replace("'", "\\'")
            params["q"] = f"name contains '{safe}' and trashed = false"
        else:
            params["q"] = "trashed = false"
        body = await self._meta("GET", "files", token=credential.access_token, params=params)
        items = [_file(item) for item in (body.get("files") or []) if isinstance(item, dict)]
        return DriveFilePage(items, body.get("nextPageToken"))

    async def get_file(self, credential: OAuthCredential, file_id: str) -> DriveFile:
        body = await self._meta(
            "GET",
            f"files/{quote(file_id, safe='')}",
            token=credential.access_token,
            params={
                "fields": "id,name,mimeType,size,parents,modifiedTime,webViewLink",
            },
        )
        return _file(body)

    async def download(self, credential: OAuthCredential, file_id: str) -> DriveDownload:
        meta = await self.get_file(credential, file_id)
        response = await call_google(
            API,
            "GET",
            f"files/{quote(file_id, safe='')}",
            token=credential.access_token,
            params={"alt": "media"},
            transport=self._transport,
        )
        raise_for_google(response, not_found="File not found")
        # Content is returned to the product only; never logged here.
        return DriveDownload(meta.id, meta.name, meta.mime_type, response.content)

    async def upload(self, credential: OAuthCredential, draft: DriveUpload) -> DriveFile:
        metadata: dict = {"name": draft.name, "mimeType": draft.mime_type}
        if draft.parent_id:
            metadata["parents"] = [draft.parent_id]
        boundary = "connector_boundary"
        preamble = (
            f"--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(metadata)}\r\n"
            f"--{boundary}\r\n"
            f"Content-Type: {draft.mime_type}\r\n\r\n"
        ).encode()
        epilogue = f"\r\n--{boundary}--\r\n".encode()
        body = preamble + draft.content + epilogue
        response = await call_google(
            UPLOAD_API,
            "POST",
            "files",
            token=credential.access_token,
            params={
                "uploadType": "multipart",
                "fields": "id,name,mimeType,size,parents,modifiedTime,webViewLink",
            },
            content=body,
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
            writes=True,
            transport=self._transport,
        )
        raise_for_google(response, writes=True, not_found="File not found")
        return _file(json_body(response))

    async def delete(self, credential: OAuthCredential, file_id: str) -> None:
        await self._meta(
            "DELETE",
            f"files/{quote(file_id, safe='')}",
            token=credential.access_token,
            writes=True,
        )
