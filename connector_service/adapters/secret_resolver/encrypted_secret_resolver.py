"""Credentials sealed with AES-256-GCM and kept in the metadata store.

Stored form: "v1:" + base64(nonce + ciphertext). The connection ID is bound in
as associated data, so a value copied to another connection will not open.
"""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from connector_service.core.credentials import Credential, KeyCredential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

PREFIX = "v1:"
NONCE_BYTES = 12


def _to_json(credential: Credential) -> bytes:
    if isinstance(credential, KeyCredential):
        data = {"type": "key", "values": credential.values}
    else:
        expires_at = credential.expires_at
        data = {
            "type": "oauth",
            "access_token": credential.access_token,
            "refresh_token": credential.refresh_token,
            "expires_at": expires_at.isoformat() if expires_at else None,
            "scopes": list(credential.scopes),
            "instance_url": credential.instance_url,
        }
    return json.dumps(data).encode()


def _from_json(raw: bytes) -> Credential:
    data = json.loads(raw)
    if data["type"] == "key":
        return KeyCredential(data["values"])
    expires_at = data["expires_at"]
    return OAuthCredential(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        expires_at=datetime.fromisoformat(expires_at) if expires_at else None,
        scopes=tuple(data["scopes"]),
        instance_url=data.get("instance_url"),  # absent in credentials saved before A11
    )


class EncryptedSecretResolver(SecretResolverService):
    def __init__(self, store: MetadataStoreService, key_base64: str) -> None:
        try:
            key = base64.b64decode(key_base64, validate=True)
        except ValueError:
            key = b""
        if len(key) != 32:
            raise RuntimeError("TOKEN_ENCRYPTION_KEY must be base64 of 32 random bytes")
        self._store = store
        self._cipher = AESGCM(key)

    async def save(self, connection_id: str, credential: Credential) -> None:
        nonce = os.urandom(NONCE_BYTES)
        sealed = nonce + self._cipher.encrypt(nonce, _to_json(credential), connection_id.encode())
        await self._store.put_secret(connection_id, PREFIX + base64.b64encode(sealed).decode())

    async def get(self, connection_id: str) -> Credential:
        sealed = await self._store.get_secret(connection_id)
        if sealed is None:
            raise ConnectorError("NEEDS_RECONNECT", "Reconnect this account before using it")
        try:
            if not sealed.startswith(PREFIX):
                raise ValueError("unknown format")
            raw = base64.b64decode(sealed[len(PREFIX):], validate=True)
            nonce, ciphertext = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
            return _from_json(self._cipher.decrypt(nonce, ciphertext, connection_id.encode()))
        except (ValueError, KeyError, InvalidTag):
            raise ConnectorError("INTERNAL_ERROR", "The stored credential could not be read") from None

    async def delete(self, connection_id: str) -> None:
        await self._store.delete_secret(connection_id)
