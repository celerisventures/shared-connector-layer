"""Language model connectors: key connect, model.list, chat.complete, and each provider's mapping."""

import asyncio
import base64
import hashlib
import json

import httpx
import pytest

from connector_service.adapters.llm.anthropic_llm import AnthropicLlm
from connector_service.adapters.llm.gemini_llm import GeminiLlm
from connector_service.adapters.llm.openai_llm import OpenAiLlm
from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import load_settings
from connector_service.core.credentials import KeyCredential
from connector_service.core.errors import ConnectorError
from connector_service.core.llm import LlmRequest

SECRET = "product-secret-for-tests"
HEADERS = {"Authorization": f"Bearer {SECRET}"}
KEY = "sk-test-1234567890"
CRED = KeyCredential({"api_key": KEY})


def make_client(*, fake: bool, adapters=None):
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"voicelink:{hashlib.sha256(SECRET.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true" if fake else "false",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    extra = {"adapters": adapters} if adapters is not None else {}
    return create_app(settings, store=store, secrets=secrets, **extra).test_client(), secrets


def data(response):
    assert response.status_code == 200, response.get_json()
    return response.get_json()["data"]


def error_code(response):
    return response.get_json()["error"]["code"]


# fake mode


@pytest.mark.parametrize("connector", ["anthropic", "openai", "gemini"])
def test_fake_models_and_a_reply(connector):
    client, _ = make_client(fake=True)
    conn = data(client.post("/v1/connections/fake", headers=HEADERS, json={"connector": connector}))
    models = data(client.post(f"/v1/connections/{conn['id']}/actions/model.list", headers=HEADERS, json={}))
    assert [m["id"] for m in models] == ["fake-small", "fake-large"]
    reply = data(
        client.post(
            f"/v1/connections/{conn['id']}/actions/chat.complete",
            headers=HEADERS,
            json={"model": "fake-small", "messages": [{"role": "user", "text": "Hello there"}]},
        )
    )
    assert reply["text"] == "Fake reply to: Hello there"
    assert reply["tool_calls"] == [] and reply["stop_reason"] == "end"


def test_chat_complete_checks_its_inputs():
    client, _ = make_client(fake=True)
    conn = data(client.post("/v1/connections/fake", headers=HEADERS, json={"connector": "openai"}))
    url = f"/v1/connections/{conn['id']}/actions/chat.complete"
    assert error_code(client.post(url, headers=HEADERS, json={"model": "x"})) == "INVALID_INPUT"
    bad_role = {"model": "x", "messages": [{"role": "system", "text": "hi"}]}
    assert error_code(client.post(url, headers=HEADERS, json=bad_role)) == "INVALID_INPUT"
    bad_temp = {"model": "x", "messages": [{"role": "user", "text": "hi"}], "temperature": 5}
    assert error_code(client.post(url, headers=HEADERS, json=bad_temp)) == "INVALID_INPUT"
    bad_model = {"model": "../../secrets", "messages": [{"role": "user", "text": "hi"}]}
    assert error_code(client.post(url, headers=HEADERS, json=bad_model)) == "INVALID_INPUT"


def test_the_catalog_lists_the_model_connectors_as_key_auth():
    client, _ = make_client(fake=False)
    listed = {c["id"]: c for c in data(client.get("/v1/connectors", headers=HEADERS))["connectors"]}
    for connector in ("anthropic", "openai", "gemini"):
        assert (listed[connector]["type"], listed[connector]["auth"]) == ("llm", "key")
        assert [a["name"] for a in listed[connector]["actions"]] == ["model.list", "chat.complete"]


# connecting with a key


def mock_registry(handler):
    registry = AdapterRegistry()
    registry.register("anthropic", real=lambda: AnthropicLlm(transport=httpx.MockTransport(handler)))
    return registry


def test_a_good_key_is_checked_then_stored_encrypted():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"data": [{"id": "claude-opus-5-5", "display_name": "Claude Opus 5.5"}]})

    client, secrets = make_client(fake=False, adapters=mock_registry(handler))
    conn = data(
        client.post(
            "/v1/connections/key",
            headers=HEADERS,
            json={"connector": "anthropic", "apiKey": f"  {KEY} ", "reference": "user-1"},
        )
    )
    assert seen[0].headers["x-api-key"] == KEY
    assert conn["account_label"] == "Anthropic key …7890"
    assert conn["reference"] == "user-1" and conn["status"] == "connected"
    stored = asyncio.run(secrets.get(conn["id"]))
    assert stored.values == {"api_key": KEY}
    listed = data(client.get("/v1/connections", headers=HEADERS))["connections"]
    assert KEY not in json.dumps(listed)


def test_a_refused_key_is_not_stored():
    client, _ = make_client(
        fake=False, adapters=mock_registry(lambda r: httpx.Response(401, json={"error": {"message": "bad key"}}))
    )
    response = client.post("/v1/connections/key", headers=HEADERS, json={"connector": "anthropic", "apiKey": KEY})
    assert error_code(response) == "INVALID_INPUT"
    assert "refused this API key" in response.get_json()["error"]["message"]
    assert data(client.get("/v1/connections", headers=HEADERS))["connections"] == []


def test_key_connect_refuses_oauth_connectors_and_bad_keys():
    client, _ = make_client(fake=False)
    gmail = client.post("/v1/connections/key", headers=HEADERS, json={"connector": "gmail", "apiKey": KEY})
    assert error_code(gmail) == "NOT_FOUND"
    short = client.post("/v1/connections/key", headers=HEADERS, json={"connector": "openai", "apiKey": "abc"})
    assert error_code(short) == "INVALID_INPUT"


# provider mappings

CONVERSATION = [
    {"role": "user", "text": "Find the email"},
    {"role": "assistant", "text": "Looking", "toolCalls": [{"id": "c1", "name": "search", "input": {"q": "x"}}]},
    {"role": "tool", "toolCallId": "c1", "name": "search", "content": {"found": 1}},
]
TOOLS = [{"name": "search", "description": "Search", "parameters": {"type": "object", "properties": {"q": {"type": "string"}}}}]


def capture(reply_json):
    sent = {}

    def handler(request):
        sent["url"] = str(request.url)
        sent["headers"] = request.headers
        sent["body"] = json.loads(request.content)
        return httpx.Response(200, json=reply_json)

    return sent, httpx.MockTransport(handler)


def test_anthropic_mapping():
    sent, transport = capture(
        {
            "content": [{"type": "text", "text": "Sending"}, {"type": "tool_use", "id": "c2", "name": "send", "input": {"to": "a"}}],
            "stop_reason": "tool_use",
            "model": "claude-opus-5-5",
            "usage": {"input_tokens": 12, "output_tokens": 7},
        }
    )
    reply = asyncio.run(
        AnthropicLlm(transport=transport).complete(
            CRED, LlmRequest(model="claude-opus-5-5", messages=CONVERSATION, system="Be brief", tools=TOOLS, temperature=0.2)
        )
    )
    body = sent["body"]
    assert sent["url"] == "https://api.anthropic.com/v1/messages"
    assert body["system"] == "Be brief" and body["temperature"] == 0.2
    assert body["tools"][0]["input_schema"]["properties"] == {"q": {"type": "string"}}
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["messages"][1]["content"][1] == {"type": "tool_use", "id": "c1", "name": "search", "input": {"q": "x"}}
    result = body["messages"][2]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "c1" and json.loads(result["content"]) == {"found": 1}
    assert reply.text == "Sending" and reply.stop_reason == "tool_use"
    assert reply.tool_calls[0].name == "send" and reply.tool_calls[0].input == {"to": "a"}
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (12, 7)


def test_openai_mapping():
    sent, transport = capture(
        {
            "choices": [
                {
                    "message": {"content": None, "tool_calls": [{"id": "c2", "type": "function", "function": {"name": "send", "arguments": "{\"to\":\"a\"}"}}]},
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
            "model": "gpt-5",
        }
    )
    reply = asyncio.run(
        OpenAiLlm(transport=transport).complete(CRED, LlmRequest(model="gpt-5", messages=CONVERSATION, system="Be brief", tools=TOOLS))
    )
    body = sent["body"]
    assert sent["headers"]["authorization"] == f"Bearer {KEY}"
    assert "temperature" not in body and body["max_completion_tokens"] == 1024
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool"]
    assert body["messages"][2]["tool_calls"][0]["function"] == {"name": "search", "arguments": "{\"q\": \"x\"}"}
    assert body["messages"][3]["tool_call_id"] == "c1"
    assert body["tools"][0]["function"]["name"] == "search"
    assert reply.text == "" and reply.stop_reason == "tool_use"
    assert reply.tool_calls[0].input == {"to": "a"}


def test_openai_lists_only_chat_models():
    def handler(request):
        return httpx.Response(
            200,
            json={"data": [{"id": "gpt-4o", "created": 1}, {"id": "text-embedding-3-small", "created": 3}, {"id": "gpt-5", "created": 2}, {"id": "gpt-4o-realtime-preview", "created": 4}]},
        )

    models = asyncio.run(OpenAiLlm(transport=httpx.MockTransport(handler)).list_models(CRED))
    assert [m.id for m in models] == ["gpt-5", "gpt-4o"]


def test_gemini_mapping_keeps_the_thought_signature():
    sent, transport = capture(
        {
            "candidates": [
                {
                    "content": {"parts": [{"text": "On it"}, {"functionCall": {"name": "send", "args": {"to": "a"}}, "thoughtSignature": "sig-1"}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 6},
        }
    )
    reply = asyncio.run(
        GeminiLlm(transport=transport).complete(CRED, LlmRequest(model="gemini-2.5-pro", messages=CONVERSATION, system="Be brief", tools=TOOLS))
    )
    body = sent["body"]
    assert sent["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-pro:generateContent"
    assert sent["headers"]["x-goog-api-key"] == KEY
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["contents"][2]["parts"][0]["functionResponse"]["name"] == "search"
    assert body["systemInstruction"] == {"parts": [{"text": "Be brief"}]}
    assert reply.stop_reason == "tool_use" and reply.tool_calls[0].signature == "sig-1"
    # The signature goes back with the call on the next turn.
    again = [
        {"role": "user", "text": "hi"},
        {"role": "assistant", "toolCalls": [{"id": "call_1", "name": "send", "input": {}, "signature": "sig-1"}]},
        {"role": "tool", "toolCallId": "call_1", "content": "ok"},
    ]
    asyncio.run(GeminiLlm(transport=transport).complete(CRED, LlmRequest(model="gemini-2.5-pro", messages=again)))
    assert sent["body"]["contents"][1]["parts"][0]["thoughtSignature"] == "sig-1"
    assert sent["body"]["contents"][2]["parts"][0]["functionResponse"]["name"] == "send"


def test_provider_errors_pass_on_only_the_message_without_the_key():
    def handler(request):
        return httpx.Response(400, json={"error": {"message": f"model 'nope' not found for key {KEY}", "secret": "x"}})

    with pytest.raises(ConnectorError) as raised:
        asyncio.run(OpenAiLlm(transport=httpx.MockTransport(handler)).complete(CRED, LlmRequest(model="nope", messages=[{"role": "user", "text": "hi"}])))
    assert raised.value.code == "INVALID_INPUT"
    assert "model 'nope' not found" in raised.value.message
    assert KEY not in raised.value.message and "secret" not in raised.value.message


def test_a_refused_key_during_a_call_needs_reconnect():
    transport = httpx.MockTransport(lambda r: httpx.Response(401, json={}))
    with pytest.raises(ConnectorError) as raised:
        asyncio.run(GeminiLlm(transport=transport).complete(CRED, LlmRequest(model="gemini-2.5-pro", messages=[{"role": "user", "text": "hi"}])))
    assert raised.value.code == "NEEDS_RECONNECT"
