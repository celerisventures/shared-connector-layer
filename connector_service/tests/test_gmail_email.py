"""Real Gmail adapter against made-up Gmail HTTP responses."""

import asyncio
import base64
import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from connector_service.adapters.email.gmail_email import GmailEmail
from connector_service.core.credentials import OAuthCredential
from connector_service.core.email import EmailDraft, EmailFilter, ReplyDraft
from connector_service.core.errors import ConnectorError

run = asyncio.run
TOKEN = OAuthCredential("ya29-test")


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def full_message(
    message_id,
    thread_id="t1",
    sender="asha@example.com",
    to="you@example.com",
    subject="Hello",
    text="Body",
    unread=True,
    internal="1700000000000",
):
    return {
        "id": message_id,
        "threadId": thread_id,
        "labelIds": ["UNREAD", "INBOX"] if unread else ["INBOX"],
        "internalDate": internal,
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "To", "value": to},
                {"name": "Subject", "value": subject},
            ],
            "body": {"data": b64(text), "size": len(text)},
        },
    }


def gmail(replies):
    requests = []
    queue = list(replies)

    def handle(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body)

    return GmailEmail(transport=httpx.MockTransport(handle)), requests


def test_send_posts_raw_mail_and_returns_ids():
    adapter, requests = gmail([(200, {"id": "m1", "threadId": "t1"})])
    result = run(
        adapter.send(
            TOKEN,
            EmailDraft(to=["asha@example.com"], subject="Hello", text="Hi"),
        )
    )
    assert (result.message_id, result.thread_id) == ("m1", "t1")
    body = json.loads(requests[0].content.decode())
    assert "raw" in body
    assert requests[0].headers["Authorization"] == "Bearer ya29-test"


def test_reply_stays_in_the_same_thread():
    adapter, requests = gmail(
        [
            (
                200,
                {
                    "id": "m1",
                    "threadId": "thread-9",
                    "payload": {
                        "headers": [
                            {"name": "Subject", "value": "Hello"},
                            {"name": "From", "value": "asha@example.com"},
                            {"name": "Message-ID", "value": "<abc@mail>"},
                        ]
                    },
                },
            ),
            (200, {"id": "m2", "threadId": "thread-9"}),
        ]
    )
    result = run(adapter.reply(TOKEN, "m1", ReplyDraft(text="Thanks")))
    assert result.thread_id == "thread-9"
    send_body = json.loads(requests[1].content.decode())
    assert send_body["threadId"] == "thread-9"


@pytest.mark.parametrize(
    "draft",
    [
        EmailDraft(to=["a@x.com"], subject="Hi\nBcc: evil@x.com", text="x"),
        EmailDraft(to=["a@x.com\nbad@x.com"], subject="Hi", text="x"),
    ],
)
def test_header_injection_is_refused(draft):
    adapter, requests = gmail([])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.send(TOKEN, draft))
    assert caught.value.code == "INVALID_INPUT"
    assert requests == []


def test_revoked_token_needs_reconnect():
    adapter, _ = gmail([(401, {"error": {"message": "Invalid Credentials"}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.send(TOKEN, EmailDraft(to=["a@x.com"], subject="Hi", text="x")))
    assert caught.value.code == "NEEDS_RECONNECT"


def test_get_message_parses_headers_and_body():
    adapter, _ = gmail([(200, full_message("m9", text="Hello there"))])
    message = run(adapter.get_message(TOKEN, "m9"))
    assert message.id == "m9"
    assert message.sender == "asha@example.com"
    assert message.to == ["you@example.com"]
    assert message.subject == "Hello"
    assert message.text == "Hello there"
    assert message.unread is True
    assert message.received_at == datetime.fromtimestamp(1700000000, tz=timezone.utc)


def test_list_messages_pages_without_repeating():
    adapter, requests = gmail(
        [
            (200, {"messages": [{"id": "m1"}, {"id": "m2"}], "nextPageToken": "p2"}),
            (200, full_message("m1")),
            (200, full_message("m2", subject="Second")),
            (200, {"messages": [{"id": "m3"}]}),
            (200, full_message("m3", subject="Third")),
        ]
    )
    first = run(
        adapter.list_messages(
            TOKEN,
            EmailFilter(sender="asha@example.com", unread=True),
            limit=2,
        )
    )
    second = run(
        adapter.list_messages(
            TOKEN,
            EmailFilter(sender="asha@example.com", unread=True),
            page_token=first.next_page_token,
            limit=2,
        )
    )
    ids = [item.id for item in first.items + second.items]
    assert ids == ["m1", "m2", "m3"]
    assert len(ids) == len(set(ids))
    assert second.next_page_token is None
    query = parse_qs(urlparse(str(requests[0].url)).query)
    assert "from:asha@example.com" in query["q"][0]
    assert "is:unread" in query["q"][0]


def test_list_new_with_no_cursor_imports_no_old_mail():
    adapter, _ = gmail([(200, {"emailAddress": "you@example.com", "historyId": "999"})])
    page = run(adapter.list_new(TOKEN, cursor=None))
    assert page.messages == []
    assert page.deleted_ids == []
    assert page.next_cursor == "999"
    assert page.next_page_token is None


def test_list_new_returns_added_mail_and_deletions():
    adapter, _ = gmail(
        [
            (
                200,
                {
                    "history": [
                        {
                            "id": "10",
                            "messagesAdded": [{"message": {"id": "m-new", "threadId": "t"}}],
                            "messagesDeleted": [{"message": {"id": "m-old"}}],
                        }
                    ],
                    "historyId": "11",
                },
            ),
            (200, full_message("m-new", subject="Just in")),
        ]
    )
    page = run(adapter.list_new(TOKEN, cursor="10"))
    assert [message.id for message in page.messages] == ["m-new"]
    assert page.deleted_ids == ["m-old"]
    assert page.next_cursor == "11"


def test_expired_history_cursor_is_cursor_expired():
    adapter, _ = gmail([(404, {"error": {"message": "Requested entity was not found."}})])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.list_new(TOKEN, cursor="1"))
    assert caught.value.code == "CURSOR_EXPIRED"
