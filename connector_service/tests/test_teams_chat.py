"""Real Teams chat adapter against made-up Graph responses (T3)."""

import asyncio

import httpx
import pytest

from connector_service.adapters.chat.teams_chat import TeamsChat, parse_channel_target
from connector_service.core.credentials import OAuthCredential
from connector_service.core.errors import ConnectorError

run = asyncio.run
TOKEN = OAuthCredential("ms-token")
TEAM = "11111111-1111-1111-1111-111111111111"
CHANNEL = "19:abcXYZ_12-@thread.tacv2"
TARGET = f"{TEAM}/{CHANNEL}"


def teams(replies):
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

    return TeamsChat(transport=httpx.MockTransport(handle)), requests


def test_bad_target_is_refused_with_no_request():
    adapter, requests = teams([])
    with pytest.raises(ConnectorError) as caught:
        run(adapter.send_message(TOKEN, "not-a-target", "hi"))
    assert caught.value.code == "INVALID_INPUT"
    assert requests == []

    with pytest.raises(ConnectorError):
        parse_channel_target(f"{TEAM}/wrong")
    with pytest.raises(ConnectorError):
        parse_channel_target(f"not-a-guid/{CHANNEL}")


def test_send_message_posts_to_channel():
    adapter, requests = teams(
        [
            (
                201,
                {
                    "id": "msg-1",
                    "createdDateTime": "2026-12-08T10:00:00Z",
                },
            )
        ]
    )
    sent = run(adapter.send_message(TOKEN, TARGET, "hello"))
    assert sent.message_id == "msg-1"
    assert sent.channel_id == TARGET
    assert str(requests[0].url).endswith(f"/teams/{TEAM}/channels/{CHANNEL}/messages")
    assert requests[0].read()  # body was sent


def test_list_channels_pages_by_team_index():
    adapter, requests = teams(
        [
            (
                200,
                {
                    "value": [
                        {"id": TEAM, "displayName": "Alpha"},
                        {
                            "id": "22222222-2222-2222-2222-222222222222",
                            "displayName": "Beta",
                        },
                    ]
                },
            ),
            (
                200,
                {
                    "value": [
                        {"id": CHANNEL, "displayName": "General"},
                    ]
                },
            ),
            (
                200,
                {
                    "value": [
                        {"id": TEAM, "displayName": "Alpha"},
                        {
                            "id": "22222222-2222-2222-2222-222222222222",
                            "displayName": "Beta",
                        },
                    ]
                },
            ),
            (
                200,
                {
                    "value": [
                        {
                            "id": "19:beta@thread.tacv2",
                            "displayName": "Random",
                        }
                    ]
                },
            ),
        ]
    )
    first = run(adapter.list_channels(TOKEN, page_token=None, limit=10))
    assert first.channels[0].id == TARGET
    assert first.channels[0].name == "Alpha / General"
    assert first.next_page_token == "1"
    second = run(adapter.list_channels(TOKEN, page_token="1", limit=10))
    assert second.channels[0].name == "Beta / Random"
    assert second.next_page_token is None


def test_get_message_unescapes_html_entities():
    adapter, _requests = teams(
        [
            (
                200,
                {
                    "id": "m1",
                    "body": {"contentType": "html", "content": "<p>A &amp; B</p>"},
                    "from": {"user": {"id": "u1", "displayName": "Asha"}},
                    "createdDateTime": "2026-12-08T10:00:00Z",
                    "messageType": "message",
                },
            )
        ]
    )
    message = run(adapter.get_message(TOKEN, TARGET, "m1"))
    assert "A & B" in message.text
    assert "&amp;" not in message.text


def test_plain_text_keeps_comparisons_and_angles():
    """Strip tags before unescape so entity-encoded < > are not eaten as tags."""
    from connector_service.adapters.chat.teams_chat import _plain_text

    # Graph HTML often encodes < > as entities; unescaping first used to turn
    # them into tag delimiters and delete the text between them.
    assert (
        _plain_text("if x &lt; 5 and y &gt; 3 then &amp; go", "html")
        == "if x < 5 and y > 3 then & go"
    )
    assert (
        _plain_text("email me at &lt;asha@example.com&gt;", "html")
        == "email me at <asha@example.com>"
    )
    assert _plain_text("<p>if x &lt; 5</p>", "html") == "if x < 5"
    # Plain text is left as typed (no unescape, no tag strip).
    assert _plain_text("x < 5 &amp; y > 3", "text") == "x < 5 &amp; y > 3"


def test_list_channels_pages_within_a_team_when_limit_is_small():
    many = [{"id": f"19:ch{i}@thread.tacv2", "displayName": f"C{i}"} for i in range(5)]
    adapter, _requests = teams(
        [
            (200, {"value": [{"id": TEAM, "displayName": "Alpha"}]}),
            (200, {"value": many}),
            (200, {"value": [{"id": TEAM, "displayName": "Alpha"}]}),
            (200, {"value": many}),
        ]
    )
    first = run(adapter.list_channels(TOKEN, page_token=None, limit=2))
    assert len(first.channels) == 2
    assert first.next_page_token == "0:2"
    second = run(adapter.list_channels(TOKEN, page_token="0:2", limit=2))
    assert len(second.channels) == 2
    assert second.channels[0].name == "Alpha / C2"
    assert second.next_page_token == "0:4"


def test_find_user_by_email_escapes_quotes():
    adapter, requests = teams(
        [
            (
                200,
                {
                    "value": [
                        {
                            "id": "u1",
                            "displayName": "Asha",
                            "mail": "o'shea@contoso.com",
                        }
                    ]
                },
            )
        ]
    )
    user = run(adapter.find_user_by_email(TOKEN, "o'shea@contoso.com"))
    assert user.id == "u1"
    assert "o''shea@contoso.com" in requests[0].url.params.get("$filter", "")
