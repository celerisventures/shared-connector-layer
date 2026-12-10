"""The real app over in-memory parts and stand-in vendors, for the A8 tests."""

import base64
import hashlib

import httpx

from connector_service.adapters.chat.fake_chat import FakeChat
from connector_service.adapters.chat.slack_raw import SlackRaw
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.tests.test_oauth_flow import (
    HEADERS,
    MEMRY_SECRET,
    OWNER,
    PUBLIC,
    RETURN_URL,
    SECRET,
    StubOAuth,
    run,
)


class RecordingOAuth(StubOAuth):
    def __init__(self):
        super().__init__()
        self.revoked, self.revoke_error = [], None

    async def revoke(self, credential):
        self.revoked.append(credential.access_token)
        if self.revoke_error:
            raise self.revoke_error


class World:
    def __init__(self, use_fake="false"):
        settings = load_settings(
            {
                "APP_ENV": "test",
                "PRODUCTS": (
                    f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()},"
                    f"memry:{hashlib.sha256(MEMRY_SECRET.encode()).hexdigest()}"
                ),
                "USE_FAKE_ADAPTERS": use_fake,
                "PUBLIC_BASE_URL": PUBLIC,
                "ALLOWED_RETURN_URLS": RETURN_URL,
            }
        )
        self.store = MemoryMetadataStore()
        self.secrets = EncryptedSecretResolver(self.store, base64.b64encode(b"k" * 32).decode())
        self.oauth = RecordingOAuth()
        self.chat = FakeChat()
        self.sent_to_slack = []
        self.slack_reply = lambda request: httpx.Response(200, json={"ok": True, "channels": []})

        def slack(request):
            self.sent_to_slack.append(request)
            return self.slack_reply(request)

        adapters, oauth_adapters, raw_adapters = (
            AdapterRegistry(),
            AdapterRegistry(),
            AdapterRegistry(),
        )
        adapters.register("slack", real=lambda: self.chat, fake=FakeChat)
        adapters.register("hubspot", fake=object)
        oauth_adapters.register("slack", real=lambda: self.oauth)
        raw_adapters.register(
            "slack", real=lambda: SlackRaw(transport=httpx.MockTransport(slack))
        )
        self.client = create_app(
            settings,
            store=self.store,
            secrets=self.secrets,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            raw_adapters=raw_adapters,
        ).test_client()

    def connect(self, connector="slack", token="xoxb-secret-token", scope=OWNER):
        connection = run(self.store.create_connection(scope, connector, "Workspace"))
        credential = (
            OAuthCredential(access_token=token) if token else KeyCredential({"fake": "true"})
        )
        run(self.secrets.save(connection.id, credential))
        return connection.id

    def act(self, connection_id, action, body=None, headers=None):
        headers = dict(HEADERS if headers is None else headers)
        if action.endswith(".send") or action.endswith(".reply") or action == "message.send":
            headers.setdefault("Idempotency-Key", f"a8-{connection_id}-{action}")
        return self.client.post(
            f"/v1/connections/{connection_id}/actions/{action}", headers=headers, json=body or {}
        )

    def disconnect(self, connection_id, headers=HEADERS):
        return self.client.delete(f"/v1/connections/{connection_id}", headers=headers)

    def raw(self, connection_id, path, headers=HEADERS, **kwargs):
        return self.client.get(
            f"/v1/connections/{connection_id}/raw/{path}", headers=headers, **kwargs
        )

    def status(self, connection_id):
        return run(self.store.get_connection(OWNER, connection_id)).status

    def secret(self, connection_id):
        return run(self.store.get_secret(connection_id))

    def audit(self):
        """(connection_id, action, outcome) for each entry."""
        return [entry[2:] for entry in self.store._audit]
