"""message.send and media.get for WhatsApp. The product names the recipient."""

from __future__ import annotations

import base64
import re

from connector_service.application import fields as f
from connector_service.application import payload as read
from connector_service.application.actions import register_action
from connector_service.core.errors import ConnectorError
from connector_service.ports.messaging_service import MessagingService

_PHONE = re.compile(r"^[0-9]{10,15}$")
_MAX_TEXT = 4096


def phone_digits(value: object, name: str = "to") -> str:
    if not isinstance(value, str) or not _PHONE.fullmatch(value):
        raise ConnectorError("INVALID_INPUT", f"{name} must be 10 to 15 digits")
    return value


def message_text(payload: dict) -> str:
    value = payload.get("text")
    if not isinstance(value, str) or not value.strip():
        raise ConnectorError("INVALID_INPUT", "text must be a non-empty string")
    if len(value) > _MAX_TEXT:
        raise ConnectorError("INVALID_INPUT", "text must be at most 4096 characters")
    return value


async def send_message(messaging: MessagingService, credential, payload: dict):
    sent = await messaging.send_message(
        credential, phone_digits(payload.get("to")), message_text(payload)
    )
    # The saved idempotency result is this object only: no message text.
    return {"messageId": sent.message_id, "to": sent.to, "sentAt": sent.sent_at}


async def get_media(messaging: MessagingService, credential, payload: dict, context):
    store, connection, settings, _secrets, _oauth = context
    media_id = read.text(payload, "mediaId")
    target = messaging
    if not settings.use_fake_adapters and hasattr(messaging, "for_connection"):
        target = messaging.for_connection(store, connection.id)
    file = await target.get_media(credential, media_id)
    return {
        "mimeType": file.mime_type,
        "filename": file.filename,
        "contentBase64": base64.b64encode(file.content).decode(),
    }


# Not SentMessage: the handler returns the id, recipient and time only,
# deliberately without the message text (it is kept out of the idempotency record).
register_action(
    "whatsapp", "message.send", send_message, writes=True,
    returns="object",
    fields=[
        f.text("to", required=True, note="Phone number in international format"),
        f.longtext("text", required=True),
    ],
)
# Not MediaFile: the handler adds the bytes as base64 for the product.
register_action(
    "whatsapp", "media.get", get_media, writes=False, needs_context=True,
    returns="object",
    fields=[f.text("mediaId", required=True)],
)


async def logout_on_disconnect(*, settings, connection, **_kwargs):
    login_id = connection.account_id
    if not login_id:
        return None
    from connector_service.config.registry import bridge_adapters

    try:
        bridge = bridge_adapters.get("whatsapp", use_fake=settings.use_fake_adapters)
        await bridge.logout(login_id)
    except ConnectorError:
        return False
    return True


from connector_service.application.disconnect_hooks import register_disconnect_hook  # noqa: E402

register_disconnect_hook("whatsapp", logout_on_disconnect)
