"""message.send, channel.list, user.findByEmail, and Teams channel watches."""

from __future__ import annotations

from connector_service.application import chat_watches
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


register_action("slack", "message.send", send_message, required=["target", "text"], writes=True)
register_action("slack", "channel.list", list_channels, required=[], writes=False)
register_action("slack", "user.findByEmail", find_user_by_email, required=["email"], writes=False)

register_action("teams", "message.send", send_message, required=["target", "text"], writes=True)
register_action("teams", "channel.list", list_channels, required=[], writes=False)
register_action("teams", "user.findByEmail", find_user_by_email, required=["email"], writes=False)
register_action(
    "teams", "channel.watch", channel_watch, required=["target"], writes=False, needs_context=True
)
register_action(
    "teams",
    "channel.unwatch",
    channel_unwatch,
    required=["target"],
    writes=False,
    needs_context=True,
)
register_action(
    "teams", "channel.watched", channel_watched, required=[], writes=False, needs_context=True
)

from connector_service.application.chat_watches import remove_connection_from_watches  # noqa: E402
from connector_service.application.disconnect_hooks import register_disconnect_hook  # noqa: E402

register_disconnect_hook("teams", remove_connection_from_watches)
