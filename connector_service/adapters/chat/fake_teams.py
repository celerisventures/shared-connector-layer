"""Made-up Teams chat and channel watches."""

from __future__ import annotations

import html
import uuid
from datetime import datetime, timezone

from connector_service.adapters.chat.fake_chat import FakeChat
from connector_service.core.chat import ChatMessage, ChatUser, Subscription
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.chat_watch_service import ChatWatchService


class FakeTeams(FakeChat, ChatWatchService):
    """Same fake channels/users as Slack, plus made-up Graph watches."""

    def __init__(self) -> None:
        self._subscriptions: dict[str, Subscription] = {}
        # token -> allowed targets; None means all targets are allowed for that token.
        self.access: dict[str, set[str] | None] = {}
        self.messages: dict[tuple[str, str, str | None], ChatMessage] = {}

    def _token_key(self, credential: Credential) -> str:
        if isinstance(credential, OAuthCredential):
            return credential.access_token
        return "key"

    async def me(self, credential: Credential) -> ChatUser:
        return ChatUser("FAKE-U-ME", "Fake Teams User", "me@example.com")

    async def ensure_channel_access(self, credential: Credential, target: str) -> None:
        if "/" not in target:
            raise ConnectorError("INVALID_INPUT", "Teams channel target must be teamId/channelId")
        allowed = self.access.get(self._token_key(credential), None)
        if allowed is not None and target not in allowed:
            raise ConnectorError("FORBIDDEN", "You do not have access to this channel")

    async def subscribe(
        self,
        credential: Credential,
        target: str,
        notification_url: str,
        client_state: str,
        expires_at: datetime,
    ) -> Subscription:
        await self.ensure_channel_access(credential, target)
        sub = Subscription(f"FAKE-SUB-{uuid.uuid4().hex[:8]}", expires_at)
        self._subscriptions[sub.id] = sub
        return sub

    async def renew(
        self, credential: Credential, subscription_id: str, expires_at: datetime
    ) -> Subscription:
        if subscription_id not in self._subscriptions:
            raise ConnectorError("NOT_FOUND", "Not found")
        sub = Subscription(subscription_id, expires_at)
        self._subscriptions[subscription_id] = sub
        return sub

    async def unsubscribe(self, credential: Credential, subscription_id: str) -> None:
        self._subscriptions.pop(subscription_id, None)

    async def list_subscriptions(self, credential: Credential) -> list[dict]:
        return [{"id": sub_id} for sub_id in self._subscriptions]

    async def get_message(
        self,
        credential: Credential,
        target: str,
        message_id: str,
        reply_id: str | None = None,
    ) -> ChatMessage:
        await self.ensure_channel_access(credential, target)
        key = (target, message_id, reply_id)
        if key in self.messages:
            message = self.messages[key]
            return ChatMessage(
                message.id,
                message.user_id,
                message.user_name,
                html.unescape(message.text),
                message.sent_at,
                message.reply_to_id,
                message.from_app,
                message.kind,
            )
        return ChatMessage(
            id=reply_id or message_id,
            user_id="FAKE-U1",
            user_name="Asha Example",
            text=html.unescape("fake message"),
            sent_at=datetime.now(timezone.utc),
            reply_to_id=message_id if reply_id else None,
            from_app=False,
            kind="message",
        )
