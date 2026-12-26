"""Drive / file actions for gdrive (B13)."""

from __future__ import annotations

import base64

from connector_service.application import fields as f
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
    register_action(
        _connector, "drive.list", list_files, writes=False,
        returns="DriveFilePage",
        fields=[
            f.text("query", note="Match words in the file name"),
            f.text("parentId", note="Only inside this folder"),
            f.page_token(),
            f.limit(),
        ],
    )
    register_action(
        _connector, "drive.get", get_file, writes=False,
        returns="DriveFile", fields=[f.text("fileId", required=True)],
    )
    # Not DriveDownload: the handler adds the bytes as base64 for the product.
    register_action(
        _connector, "drive.download", download_file, writes=False,
        returns="object", fields=[f.text("fileId", required=True)],
    )
    register_action(
        _connector, "drive.upload", upload_file, writes=True,
        returns="DriveFile",
        fields=[
            f.text("name", required=True),
            f.text("mimeType", required=True, note="For example application/pdf"),
            f.file("contentBase64", required=True, note="The file's bytes, base64 encoded"),
            f.text("parentId", note="The folder to put it in"),
        ],
    )
    register_action(
        _connector, "drive.delete", delete_file, writes=True,
        returns="object", fields=[f.text("fileId", required=True)],
    )
