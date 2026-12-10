"""Drive / file actions for gdrive (B13)."""

from __future__ import annotations

import base64

from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.core.drive import DriveUpload
from connector_service.core.errors import ConnectorError
from connector_service.ports.file_service import FileService

CONNECTORS = ("gdrive",)


def _content_bytes(payload: dict) -> bytes:
    raw = payload.get("contentBase64")
    if not isinstance(raw, str) or not raw.strip():
        raise ConnectorError("INVALID_INPUT", "contentBase64 must be a non-empty string")
    try:
        return base64.b64decode(raw, validate=True)
    except Exception:
        raise ConnectorError("INVALID_INPUT", "contentBase64 is not valid base64") from None


async def list_files(files: FileService, credential, payload: dict):
    return await files.list_files(
        credential,
        read.optional_text(payload, "pageToken"),
        read.limit(payload, 50),
        read.optional_text(payload, "query"),
        read.optional_text(payload, "parentId"),
    )


async def get_file(files: FileService, credential, payload: dict):
    return await files.get_file(credential, read.text(payload, "fileId"))


async def download_file(files: FileService, credential, payload: dict):
    downloaded = await files.download(credential, read.text(payload, "fileId"))
    # Never put raw bytes in audit; return base64 for the product only.
    return {
        "id": downloaded.id,
        "name": downloaded.name,
        "mime_type": downloaded.mime_type,
        "contentBase64": base64.b64encode(downloaded.content).decode(),
    }


async def upload_file(files: FileService, credential, payload: dict):
    return await files.upload(
        credential,
        DriveUpload(
            name=read.text(payload, "name"),
            mime_type=read.text(payload, "mimeType"),
            content=_content_bytes(payload),
            parent_id=read.optional_text(payload, "parentId"),
        ),
    )


async def delete_file(files: FileService, credential, payload: dict):
    await files.delete(credential, read.text(payload, "fileId"))
    return {"deleted": True}


for _connector in CONNECTORS:
    register_action(_connector, "drive.list", list_files, required=[], writes=False)
    register_action(_connector, "drive.get", get_file, required=["fileId"], writes=False)
    register_action(_connector, "drive.download", download_file, required=["fileId"], writes=False)
    register_action(
        _connector,
        "drive.upload",
        upload_file,
        required=["name", "mimeType", "contentBase64"],
        writes=True,
    )
    register_action(_connector, "drive.delete", delete_file, required=["fileId"], writes=True)
