"""Real Outlook adapter against made-up Graph HTTP responses (B5/B6)."""

import asyncio

import httpx
import pytest

from connector_service.adapters.email.outlook_email import OutlookEmail
from connector_service.core.credentials import OAuthCredential
from connector_service.core.email import EmailDraft, EmailFilter, ReplyDraft
from connector_service.core.errors import ConnectorError

run = asyncio.run
TOKEN = OAuthCredential("ms-token")


def outlook(replies):
    requests = []
    queue = list(replies)

    def handle(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        if body is None:
            return httpx.Response(status)
        return httpx.Response(status, json=body)

    return OutlookEmail(transport=httpx.MockTransport(handle)), requests


def test_send_creates_draft_then_sends_with_immutable_prefer():
    adapter, requests = outlook(
        [
            (201, {"id": "draft-1", "conversationId": "conv-1"}),
            (202, None),
        ]
    )
    result = run(
        adapter.send(
            TOKEN,
            EmailDraft(to=["asha@example.com"], subject="Hello", text="Hi"),
        )
    )
    assert (result.message_id, result.thread_id) == ("draft-1", "conv-1")
    assert 'IdType="ImmutableId"' in requests[0].headers.get("Prefer", "")
    assert requests[0].url.path.endswith("/me/messages")
    assert str(requests[1].url).endswith("/me/messages/draft-1/send")


def test_header_injection_is_refused():
    adapter, requests = outlook([])
    with pytest.raises(ConnectorError) as caught:
        run(
            adapter.send(
                TOKEN,
                EmailDraft(to=["a@x.com"], subject="Hi\nBcc: evil@x.com", text="x"),
            )
        )
    assert caught.value.code == "INVALID_INPUT"
    assert requests == []


def test_reply_stays_in_conversation():
    adapter, requests = outlook(
        [
            (201, {"id": "reply-1", "conversationId": "conv-9"}),
            (200, {"id": "reply-1"}),
            (202, None),
        ]
    )
    result = run(adapter.reply(TOKEN, "orig-1", ReplyDraft(text="Thanks")))
    assert result.thread_id == "conv-9"
    assert "createReply" in str(requests[0].url)


def test_get_and_list_inbox():
    message = {
        "id": "m1",
        "conversationId": "c1",
        "subject": "Hello",
        "body": {"contentType": "Text", "content": "Body"},
        "from": {"emailAddress": {"address": "asha@example.com"}},
        "toRecipients": [{"emailAddress": {"address": "you@example.com"}}],
        "receivedDateTime": "2026-12-01T10:00:00Z",
        "isRead": False,
        "hasAttachments": True,
        "attachments": [
            {
                "name": "note.pdf",
                "contentType": "application/pdf",
                "size": 12,
                "isInline": False,
            },
            {
                "name": "cid-img",
                "contentType": "image/png",
                "size": 3,
                "isInline": True,
            },
        ],
    }
    adapter, requests = outlook(
        [
            (200, message),
            (200, {"value": [message]}),
        ]
    )
    got = run(adapter.get_message(TOKEN, "m1"))
    assert got.id == "m1"
    assert got.unread is True
    assert len(got.attachments) == 1
    assert got.attachments[0].name == "note.pdf"
    assert requests[0].url.params.get("$expand")
    page = run(adapter.list_messages(TOKEN, EmailFilter()))
    assert page.items[0].id == "m1"
    assert "inbox/messages" in str(requests[1].url)
    assert requests[1].url.params.get("$orderby") == "receivedDateTime desc"


def test_list_sender_unread_do_not_send_combined_graph_filter():
    """Avoid Graph's ban on from/isRead $filter with $orderby receivedDateTime."""
    message = {
        "id": "m1",
        "conversationId": "c1",
        "subject": "Hello",
        "body": {"contentType": "Text", "content": "Body"},
        "from": {"emailAddress": {"address": "asha@example.com"}},
        "toRecipients": [],
        "receivedDateTime": "2026-12-01T10:00:00Z",
        "isRead": False,
    }
    other = {
        **message,
        "id": "m2",
        "from": {"emailAddress": {"address": "other@example.com"}},
        "isRead": True,
    }
    adapter, requests = outlook([(200, {"value": [message, other]})])
    page = run(
        adapter.list_messages(
            TOKEN, EmailFilter(sender="asha@example.com", unread=True)
        )
    )
    assert [m.id for m in page.items] == ["m1"]
    params = requests[0].url.params
    assert params.get("$orderby") == "receivedDateTime desc"
    assert "from/emailAddress" not in (params.get("$filter") or "")
    assert "isRead" not in (params.get("$filter") or "")
    assert params.get("$filter") is None


def test_list_and_list_new_refuse_non_graph_absolute_urls():
    """page_token/cursor must not send the Microsoft token off Graph."""
    adapter, requests = outlook([])
    with pytest.raises(ConnectorError) as caught:
        run(
            adapter.list_messages(
                TOKEN,
                EmailFilter(),
                page_token="https://attacker.example/steal",
            )
        )
    assert caught.value.code == "INVALID_INPUT"
    assert requests == []

    adapter, requests = outlook([])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.list_new(TOKEN, cursor="https://attacker.example/steal"))
    assert caught.value.code == "INVALID_INPUT"
    assert requests == []


def test_list_new_bootstrap_uses_change_type_created():
    adapter, requests = outlook(
        [
            (
                200,
                {
                    "value": [{"id": "old", "subject": "skip"}],
                    "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=tok&changeType=created",
                },
            ),
            (
                200,
                {
                    "value": [
                        {
                            "id": "new-1",
                            "conversationId": "c2",
                            "subject": "New",
                            "body": {"contentType": "Text", "content": "Hi"},
                            "from": {"emailAddress": {"address": "a@x.com"}},
                            "toRecipients": [],
                            "receivedDateTime": "2026-12-08T10:00:00Z",
                            "isRead": True,
                            "hasAttachments": True,
                            "attachments": [
                                {
                                    "name": "invoice.pdf",
                                    "contentType": "application/pdf",
                                    "size": 40,
                                    "isInline": False,
                                }
                            ],
                        },
                        {"id": "gone-1", "@removed": {"reason": "deleted"}},
                    ],
                    "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=tok2&changeType=created",
                },
            ),
        ]
    )
    start = run(adapter.list_new(TOKEN, cursor=None))
    assert start.messages == []
    assert "deltatoken=tok" in (start.next_cursor or "")
    assert requests[0].url.params.get("changeType") == "created"
    assert requests[0].url.params.get("$expand")
    page = run(adapter.list_new(TOKEN, cursor=start.next_cursor))
    assert [m.id for m in page.messages] == ["new-1"]
    assert page.messages[0].attachments[0].name == "invoice.pdf"
    assert page.deleted_ids == ["gone-1"]


def test_list_new_skips_delta_items_without_received_datetime():
    """Graph may still emit read/unread rows under changeType=created."""
    adapter, _ = outlook(
        [
            (
                200,
                {
                    "value": [
                        {
                            "id": "read-leak",
                            "isRead": True,
                            # no receivedDateTime — not a real create payload
                        },
                        {
                            "id": "new-ok",
                            "conversationId": "c3",
                            "subject": "Real",
                            "body": {"contentType": "Text", "content": "Hi"},
                            "from": {"emailAddress": {"address": "a@x.com"}},
                            "toRecipients": [],
                            "receivedDateTime": "2026-12-08T11:00:00Z",
                            "isRead": False,
                        },
                    ],
                    "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=tok4&changeType=created",
                },
            ),
        ]
    )
    page = run(
        adapter.list_new(
            TOKEN,
            cursor="https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=tok3&changeType=created",
        )
    )
    assert [m.id for m in page.messages] == ["new-ok"]


def test_expired_delta_is_cursor_expired():
    adapter, _ = outlook([(410, {"error": {"code": "syncStateNotFound"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.list_new(TOKEN, cursor="https://graph.microsoft.com/v1.0/delta?old"))
    assert caught.value.code == "CURSOR_EXPIRED"


def test_revoked_token_needs_reconnect():
    adapter, _ = outlook([(401, {"error": {"code": "InvalidAuthenticationToken"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.get_message(TOKEN, "m1"))
    assert caught.value.code == "NEEDS_RECONNECT"
