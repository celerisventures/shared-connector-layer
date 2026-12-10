"""email.send, email.reply, email.get, email.list, email.listNew."""

from __future__ import annotations

from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.core.email import EmailDraft, EmailFilter, ReplyDraft
from connector_service.ports.email_service import EmailService

CONNECTORS = ("gmail", "outlook")


async def send(mail: EmailService, credential, payload: dict):
    return await mail.send(
        credential,
        EmailDraft(
            to=read.addresses(payload, "to"),
            subject=read.text(payload, "subject"),
            text=read.text(payload, "text"),
            cc=read.optional_addresses(payload, "cc"),
            bcc=read.optional_addresses(payload, "bcc"),
            html=read.optional_html(payload),
        ),
    )


async def reply(mail: EmailService, credential, payload: dict):
    return await mail.reply(
        credential,
        read.text(payload, "messageId"),
        ReplyDraft(
            text=read.text(payload, "text"),
            html=read.optional_html(payload),
            reply_all=read.flag(payload, "replyAll"),
        ),
    )


async def get_message(mail: EmailService, credential, payload: dict):
    return await mail.get_message(credential, read.text(payload, "messageId"))


async def list_messages(mail: EmailService, credential, payload: dict):
    return await mail.list_messages(
        credential,
        EmailFilter(
            sender=read.optional_text(payload, "sender"),
            subject=read.optional_text(payload, "subject"),
            after=read.optional_time(payload, "after"),
            before=read.optional_time(payload, "before"),
            unread=read.optional_bool(payload, "unread"),
        ),
        read.optional_text(payload, "pageToken"),
        read.limit(payload, 50),
    )


async def list_new(mail: EmailService, credential, payload: dict):
    return await mail.list_new(
        credential,
        read.optional_text(payload, "cursor"),
        read.optional_text(payload, "pageToken"),
    )


for _connector in CONNECTORS:
    register_action(_connector, "email.send", send, required=["to", "subject", "text"], writes=True)
    register_action(
        _connector, "email.reply", reply, required=["messageId", "text"], writes=True
    )
    register_action(_connector, "email.get", get_message, required=["messageId"], writes=False)
    register_action(_connector, "email.list", list_messages, required=[], writes=False)
    register_action(_connector, "email.listNew", list_new, required=[], writes=False)
