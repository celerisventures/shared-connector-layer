"""The real Slack adapter, against made-up Slack responses."""

import asyncio
from datetime import datetime, timezone
from urllib.parse import parse_qs

import httpx
import pytest

from connector_service.core.chat import Channel, ChannelPage, ChatUser, SentMessage
from connector_service.core.credentials import KeyCredential, OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
TOKEN = OAuthCredential("xoxb-token")
POSTED = {"ok": True, "channel": "C123", "ts": "1796378400.000200"}


def slack(reply, status=200):
    from connector_service.adapters.chat.slack_chat import SlackChat

    requests = []

    def handle(request):
        requests.append(request)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return httpx.Response(status, text=reply)
        return httpx.Response(status, json=reply)

    return SlackChat(transport=httpx.MockTransport(handle)), requests


def form(request):
    return {name: values[0] for name, values in parse_qs(request.content.decode()).items()}


def send(adapter, credential=TOKEN):
    return adapter.send_message(credential, "C123", "hello <there> & you")


def test_send_message():
    adapter, requests = slack(POSTED)
    sent = run(send(adapter))
    sent_at = datetime.fromtimestamp(1796378400.0002, timezone.utc)
    assert sent == SentMessage("1796378400.000200", "C123", sent_at)
    [request] = requests
    assert str(request.url) == "https://slack.com/api/chat.postMessage"
    assert request.headers["Authorization"] == "Bearer xoxb-token"
    assert form(request) == {"channel": "C123", "text": "hello <there> & you"}


def test_list_channels_passes_paging_both_ways():
    adapter, requests = slack(
        {
            "ok": True,
            "channels": [{"id": "C1", "name": "general", "topic": {}}],
            "response_metadata": {"next_cursor": "next=="},
        }
    )
    page = run(adapter.list_channels(TOKEN, "this==", 20))
    assert page == ChannelPage([Channel("C1", "general")], "next==")
    assert str(requests[0].url) == "https://slack.com/api/conversations.list"
    assert form(requests[0]) == {
        "types": "public_channel", "exclude_archived": "true", "limit": "20", "cursor": "this==",
    }


def test_last_page_has_no_token():
    adapter, requests = slack({"ok": True, "channels": [], "response_metadata": {"next_cursor": ""}})
    assert run(adapter.list_channels(TOKEN)).next_page_token is None
    assert "cursor" not in form(requests[0])


def test_find_user_by_email():
    adapter, requests = slack(
        {
            "ok": True,
            "user": {"id": "U1", "name": "asha", "real_name": "Asha K",
                     "profile": {"email": "asha@example.com"}},
        }
    )
    user = run(adapter.find_user_by_email(TOKEN, "asha@example.com"))
    assert user == ChatUser("U1", "Asha K", "asha@example.com")
    assert str(requests[0].url) == "https://slack.com/api/users.lookupByEmail"
    assert form(requests[0]) == {"email": "asha@example.com"}


@pytest.mark.parametrize(
    "error, code",
    [
        ("ratelimited", "RATE_LIMITED"),
        ("invalid_auth", "NEEDS_RECONNECT"),
        ("token_revoked", "NEEDS_RECONNECT"),
        ("not_authed", "NEEDS_RECONNECT"),
        ("channel_not_found", "NOT_FOUND"),
        ("users_not_found", "NOT_FOUND"),
        ("not_in_channel", "FORBIDDEN"),
        ("is_archived", "FORBIDDEN"),
        ("missing_scope", "FORBIDDEN"),
        ("msg_too_long", "INVALID_INPUT"),
        ("invalid_cursor", "INVALID_INPUT"),
        ("something_new", "PROVIDER_ERROR"),
    ],
)
def test_ok_false_is_an_error(error, code):
    adapter, _ = slack({"ok": False, "error": error})
    with pytest.raises(ConnectorError) as caught:
        run(send(adapter))
    assert caught.value.code == code
    assert "xoxb" not in caught.value.message
    assert "something_new" not in caught.value.message


def failure(reply, status=200, call=send):
    adapter, requests = slack(reply, status)
    with pytest.raises(ConnectorError) as caught:
        run(call(adapter))
    assert len(requests) == 1  # never sent again by itself
    return caught.value.code, caught.value.retryable


@pytest.mark.parametrize(
    "reply, status",
    [
        (httpx.ReadTimeout("slow"), 200),
        (httpx.RemoteProtocolError("dropped"), 200),
        ("<html>oops</html>", 503),
        ({"ok": False, "error": "internal_error"}, 200),
        ({"ok": False, "error": "fatal_error"}, 500),
    ],
)
def test_send_that_may_have_gone_through_is_outcome_unknown(reply, status):
    assert failure(reply, status) == ("OUTCOME_UNKNOWN", False)


@pytest.mark.parametrize("reply", [httpx.ConnectError("refused"), httpx.ConnectTimeout("slow")])
def test_send_that_never_left_can_be_retried(reply):
    assert failure(reply) == ("PROVIDER_ERROR", True)


def test_a_read_that_times_out_can_be_retried():
    assert failure(httpx.ReadTimeout("slow"), call=lambda a: a.list_channels(TOKEN)) == (
        "PROVIDER_ERROR",
        True,
    )


def test_a_fake_connection_cannot_be_used_for_real():
    adapter, requests = slack(POSTED)
    with pytest.raises(ConnectorError) as caught:
        run(send(adapter, KeyCredential({"fake": "true"})))
    assert caught.value.code == "NEEDS_RECONNECT"
    assert requests == []


def test_slack_is_registered_as_a_real_adapter():
    from connector_service.adapters.chat.slack_chat import SlackChat
    from connector_service.config.registry import adapters

    assert isinstance(adapters.get("slack", use_fake=False), SlackChat)
