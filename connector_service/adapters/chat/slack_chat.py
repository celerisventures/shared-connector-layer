"""Slack as a ChatService, using the workspace's bot token."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from connector_service.adapters.chat.slack_api import call_slack
from connector_service.core.chat import Channel, ChannelPage, ChatUser, SentMessage
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.chat_service import ChatService


class SlackChat(ChatService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _call(
        self, credential: Credential, method: str, data: dict, *, writes: bool = False
    ) -> dict:
        if not isinstance(credential, OAuthCredential):  # e.g. a fake connection
            raise ConnectorError("NEEDS_RECONNECT", "Connect Slack to use this")
        return await call_slack(
            method, data=data, token=credential.access_token, writes=writes,
            transport=self._transport,
        )

    async def send_message(self, credential: Credential, target: str, text: str) -> SentMessage:
        body = await self._call(
            credential, "chat.postMessage", {"channel": target, "text": text}, writes=True
        )
        sent_at = datetime.fromtimestamp(float(body["ts"]), timezone.utc)
        return SentMessage(body["ts"], body["channel"], sent_at)

    async def list_channels(
        self, credential: Credential, page_token: str | None = None, limit: int = 100
    ) -> ChannelPage:
        # Public channels only: private ones need the groups:read scope.
        data = {"types": "public_channel", "exclude_archived": "true", "limit": str(limit)}
        if page_token:
            data["cursor"] = page_token
        body = await self._call(credential, "conversations.list", data)
        channels = [Channel(item["id"], item["name"]) for item in body["channels"]]
        next_token = (body.get("response_metadata") or {}).get("next_cursor") or None
        return ChannelPage(channels, next_token)

    async def find_user_by_email(self, credential: Credential, email: str) -> ChatUser:
        body = await self._call(credential, "users.lookupByEmail", {"email": email})
        user = body["user"]
        profile = user.get("profile") or {}
        name = user.get("real_name") or user.get("name") or ""
        return ChatUser(user["id"], name, profile.get("email") or email)
