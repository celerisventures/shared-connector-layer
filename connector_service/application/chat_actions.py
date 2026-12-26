"""message.send, channel.list, user.findByEmail, and Teams channel watches."""

from __future__ import annotations

from connector_service.application import chat_watches
from connector_service.application import fields as f
from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.ports.chat_service import ChatService


async def send_message(chat: ChatService, credential, payload: dict):
    return await chat.send_message(
        credential, read.text(payload, "target"), read.text(payload, "text")
    )


async def list_channels(chat: ChatService, credential, payload: dict):
    return await chat.list_channels(
        credential, read.optional_text(payload, "pageToken"), read.limit(payload, 100)
    )


async def find_user_by_email(chat: ChatService, credential, payload: dict):
    return await chat.find_user_by_email(credential, read.text(payload, "email"))


async def channel_watch(adapter, credential, payload: dict, context):
    store, connection, settings, _secrets, _oauth = context
    return await chat_watches.watch_channel(
        store=store,
        settings=settings,
        connection=connection,
        credential=credential,
        adapter=adapter,
        target=read.text(payload, "target"),
    )


async def channel_unwatch(adapter, credential, payload: dict, context):
    store, connection, settings, secrets, oauth_adapters = context
    return await chat_watches.unwatch_channel(
        store=store,
        secrets=secrets,
        settings=settings,
        connection=connection,
        credential=credential,
        adapter=adapter,
        target=read.text(payload, "target"),
        oauth_adapters=oauth_adapters,
    )


async def channel_watched(adapter, credential, payload: dict, context):
    store, connection, _settings, _secrets, _oauth = context
    return await chat_watches.list_watched(
        store=store, connection=connection, credential=credential
    )


_SEND = [
    f.text("target", required=True, note="Channel id or name, or a user id"),
    f.longtext("text", required=True),
]
_LIST_CHANNELS = [f.page_token(), f.limit()]
_FIND_USER = [f.text("email", required=True)]
_TARGET = [f.text("target", required=True, note="Channel id or name")]


def _chat(connector: str) -> None:
    register_action(
        connector, "message.send", send_message, writes=True,
        returns="SentMessage", fields=_SEND,
    )
    register_action(
        connector, "channel.list", list_channels, writes=False,
        returns="ChannelPage", fields=_LIST_CHANNELS,
    )
    register_action(
        connector, "user.findByEmail", find_user_by_email, writes=False,
        returns="ChatUser", fields=_FIND_USER,
    )


_chat("slack")
_chat("teams")

# Teams only: the service watches a channel and forwards its messages as events.
register_action(
    "teams", "channel.watch", channel_watch, writes=False, needs_context=True,
    returns="object", fields=_TARGET,
)
register_action(
    "teams", "channel.unwatch", channel_unwatch, writes=False, needs_context=True,
    returns="object", fields=_TARGET,
)
register_action(
    "teams", "channel.watched", channel_watched, writes=False, needs_context=True,
    returns="object", fields=[],
)
