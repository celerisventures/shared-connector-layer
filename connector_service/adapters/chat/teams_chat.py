"""Microsoft Teams as a ChatService (channel messages)."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone

import httpx

from connector_service.adapters.email.outlook_api import call_graph
from connector_service.core.chat import (
    Channel,
    ChannelPage,
    ChatMessage,
    ChatUser,
    SentMessage,
    Subscription,
)
from connector_service.core.credentials import Credential, OAuthCredential
from connector_service.core.errors import ConnectorError
from connector_service.ports.chat_service import ChatService
from connector_service.ports.chat_watch_service import ChatWatchService

# GUID team id + Teams channel id (CONNECTOR_TEAMS_GUIDE §4.1).
_TEAM_ID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_CHANNEL_ID = re.compile(r"^19:[A-Za-z0-9_\-]+@thread\.(tacv2|skype)$")


def parse_channel_target(target: str) -> tuple[str, str]:
    """Return (team_id, channel_id). Raises INVALID_INPUT before any Graph call."""
    if target.count("/") != 1:
        raise ConnectorError(
            "INVALID_INPUT", "Teams channel target must be teamId/channelId"
        )
    team_id, channel_id = target.split("/", 1)
    if not _TEAM_ID.fullmatch(team_id) or not _CHANNEL_ID.fullmatch(channel_id):
        raise ConnectorError(
            "INVALID_INPUT", "Teams channel target must be teamId/channelId"
        )
    return team_id, channel_id


def _plain_text(content: str, content_type: str) -> str:
    # Plain text: leave as typed (including raw < >). HTML: strip tags first so
    # "x < 5" is not treated as a tag, then unescape entities like &amp;.
    text = content or ""
    if str(content_type or "").lower() == "text":
        return text
    stripped = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(stripped).replace("\xa0", " ").strip()


def _parse_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


class TeamsChat(ChatService, ChatWatchService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _call(
        self,
        method: str,
        path: str,
        *,
        token: str,
        params: dict | None = None,
        json_body: dict | None = None,
        writes: bool = False,
    ) -> dict | None:
        return await call_graph(
            method,
            path,
            token=token,
            params=params,
            json_body=json_body,
            writes=writes,
            transport=self._transport,
        )

    def _token(self, credential: Credential) -> str:
        if not isinstance(credential, OAuthCredential):
            raise ConnectorError("NEEDS_RECONNECT", "Connect Teams to use this")
        return credential.access_token

    async def send_message(self, credential: Credential, target: str, text: str) -> SentMessage:
        team_id, channel_id = parse_channel_target(target)
        token = self._token(credential)
        body = await self._call(
            "POST",
            f"teams/{team_id}/channels/{channel_id}/messages",
            token=token,
            json_body={"body": {"contentType": "text", "content": text}},
            writes=True,
        )
        if not body or not body.get("id"):
            raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return a message id")
        created = body.get("createdDateTime")
        sent_at = (
            datetime.fromisoformat(str(created).replace("Z", "+00:00"))
            if created
            else datetime.now(timezone.utc)
        )
        if sent_at.tzinfo is None:
            sent_at = sent_at.replace(tzinfo=timezone.utc)
        return SentMessage(str(body["id"]), target, sent_at)

    async def list_channels(
        self, credential: Credential, page_token: str | None = None, limit: int = 100
    ) -> ChannelPage:
        # Page token: team index, or "teamIndex:channelOffset" (no Graph URLs).
        token = self._token(credential)
        index, offset = 0, 0
        if page_token is not None:
            parts = page_token.split(":", 1)
            if not parts[0].isdigit() or (len(parts) == 2 and not parts[1].isdigit()):
                raise ConnectorError("INVALID_INPUT", "pageToken must be a team index")
            index = int(parts[0])
            offset = int(parts[1]) if len(parts) == 2 else 0
        teams_body = await self._call("GET", "me/joinedTeams", token=token)
        teams = [
            item
            for item in (teams_body or {}).get("value") or []
            if isinstance(item, dict) and item.get("id")
        ]
        if index < 0 or index >= len(teams):
            return ChannelPage([], None)
        team = teams[index]
        team_id = str(team["id"])
        team_name = str(team.get("displayName") or "Team")
        channels_body = await self._call(
            "GET",
            f"teams/{team_id}/channels",
            token=token,
            params={"$select": "id,displayName"},
        )
        all_channels: list[Channel] = []
        for item in (channels_body or {}).get("value") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            channel_id = str(item["id"])
            name = str(item.get("displayName") or channel_id)
            all_channels.append(Channel(f"{team_id}/{channel_id}", f"{team_name} / {name}"))
        slice_end = offset + max(1, limit)
        channels = all_channels[offset:slice_end]
        if slice_end < len(all_channels):
            next_token = f"{index}:{slice_end}"
        elif index + 1 < len(teams):
            next_token = str(index + 1)
        else:
            next_token = None
        return ChannelPage(channels, next_token)

    async def find_user_by_email(self, credential: Credential, email: str) -> ChatUser:
        token = self._token(credential)
        safe = email.strip().replace("'", "''")
        body = await self._call(
            "GET",
            "users",
            token=token,
            params={
                "$filter": f"mail eq '{safe}' or userPrincipalName eq '{safe}'",
                "$select": "id,displayName,mail,userPrincipalName",
            },
        )
        for item in (body or {}).get("value") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            return ChatUser(
                str(item["id"]),
                str(item.get("displayName") or ""),
                str(item.get("mail") or item.get("userPrincipalName") or email.strip()),
            )
        raise ConnectorError("NOT_FOUND", "User not found")

    async def me(self, credential: Credential) -> ChatUser:
        token = self._token(credential)
        body = await self._call(
            "GET", "me", token=token, params={"$select": "id,displayName,mail,userPrincipalName"}
        )
        if not body or not body.get("id"):
            raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return the signed-in user")
        return ChatUser(
            str(body["id"]),
            str(body.get("displayName") or ""),
            str(body.get("mail") or body.get("userPrincipalName") or ""),
        )

    async def ensure_channel_access(self, credential: Credential, target: str) -> None:
        team_id, channel_id = parse_channel_target(target)
        token = self._token(credential)
        try:
            body = await self._call(
                "GET",
                f"teams/{team_id}/channels/{channel_id}",
                token=token,
                params={"$select": "id"},
            )
        except ConnectorError as error:
            if error.code in ("NOT_FOUND", "FORBIDDEN"):
                raise ConnectorError(
                    "FORBIDDEN", "You do not have access to this channel"
                ) from None
            raise
        if not body or not body.get("id"):
            raise ConnectorError("FORBIDDEN", "You do not have access to this channel")

    async def subscribe(
        self,
        credential: Credential,
        target: str,
        notification_url: str,
        client_state: str,
        expires_at: datetime,
    ) -> Subscription:
        team_id, channel_id = parse_channel_target(target)
        token = self._token(credential)
        body = await self._call(
            "POST",
            "subscriptions",
            token=token,
            json_body={
                "changeType": "created",
                "resource": f"/teams/{team_id}/channels/{channel_id}/messages",
                "notificationUrl": notification_url,
                "lifecycleNotificationUrl": notification_url,
                "clientState": client_state,
                "expirationDateTime": expires_at.astimezone(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
            },
            writes=True,
        )
        if not body or not body.get("id"):
            raise ConnectorError("PROVIDER_ERROR", "Microsoft did not return a subscription id")
        return Subscription(str(body["id"]), _parse_time(body.get("expirationDateTime")))

    async def renew(
        self, credential: Credential, subscription_id: str, expires_at: datetime
    ) -> Subscription:
        token = self._token(credential)
        body = await self._call(
            "PATCH",
            f"subscriptions/{subscription_id}",
            token=token,
            json_body={
                "expirationDateTime": expires_at.astimezone(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
            },
            writes=True,
        )
        if not body or not body.get("id"):
            raise ConnectorError("PROVIDER_ERROR", "Microsoft did not renew the subscription")
        return Subscription(str(body["id"]), _parse_time(body.get("expirationDateTime")))

    async def unsubscribe(self, credential: Credential, subscription_id: str) -> None:
        token = self._token(credential)
        try:
            await self._call(
                "DELETE", f"subscriptions/{subscription_id}", token=token, writes=True
            )
        except ConnectorError as error:
            if error.code == "NOT_FOUND":
                return
            raise

    async def list_subscriptions(self, credential: Credential) -> list[dict]:
        token = self._token(credential)
        body = await self._call("GET", "subscriptions", token=token)
        return [
            item
            for item in (body or {}).get("value") or []
            if isinstance(item, dict) and item.get("id")
        ]

    async def get_message(
        self,
        credential: Credential,
        target: str,
        message_id: str,
        reply_id: str | None = None,
    ) -> ChatMessage:
        team_id, channel_id = parse_channel_target(target)
        token = self._token(credential)
        path = f"teams/{team_id}/channels/{channel_id}/messages/{message_id}"
        if reply_id:
            path = f"{path}/replies/{reply_id}"
        body = await self._call("GET", path, token=token)
        if not body or not body.get("id"):
            raise ConnectorError("NOT_FOUND", "Not found")
        content = body.get("body") or {}
        from_block = body.get("from") or {}
        user = from_block.get("user") or {}
        application = from_block.get("application")
        reply_to = body.get("replyToId")
        return ChatMessage(
            id=str(body["id"]),
            user_id=str(user.get("id") or ""),
            user_name=str(user.get("displayName") or ""),
            text=_plain_text(str(content.get("content") or ""), str(content.get("contentType") or "")),
            sent_at=_parse_time(body.get("createdDateTime")),
            reply_to_id=str(reply_to) if reply_to else None,
            from_app=bool(application),
            kind=str(body.get("messageType") or "message"),
        )
