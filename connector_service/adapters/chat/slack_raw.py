"""Slack's own read methods, passed through.

Only the methods listed here: Slack also accepts GET for methods that write.
"""

from __future__ import annotations

import httpx

from connector_service.adapters.chat.slack_api import call_slack
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.errors import ConnectorError


class SlackRaw:
    paths = frozenset(
        {
            "auth.test",
            "conversations.history",
            "conversations.info",
            "conversations.list",
            "conversations.members",
            "conversations.replies",
            "users.info",
            "users.list",
            "users.lookupByEmail",
        }
    )

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def get(self, credential: Credential, path: str, params: dict[str, str]) -> dict:
        if path not in self.paths:
            raise ConnectorError("NOT_FOUND", "This path is not available")
        if not isinstance(credential, OAuthCredential):
            raise ConnectorError("NEEDS_RECONNECT", "Connect Slack to use this")
        # Fixed host, no redirects, no caller headers, and ok: false becomes an error.
        body = await call_slack(
            path, data=params, token=credential.access_token, transport=self._transport
        )
        return {"status": 200, "body": body}
