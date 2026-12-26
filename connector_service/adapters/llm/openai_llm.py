"""OpenAI as an LlmService, over Chat Completions."""

from __future__ import annotations

import json

import httpx

from connector_service.adapters.llm import messages as msg
from connector_service.adapters.llm.llm_http import (
    COMPLETE_TIMEOUT_SECONDS,
    api_key,
    call_llm,
    check_model_id,
)
from connector_service.core.credentials import KeyCredential
from connector_service.core.llm import LlmModel, LlmReply, LlmRequest, LlmUsage, ToolCall
from connector_service.ports.llm_service import LlmService

BASE_URL = "https://api.openai.com/v1"
NAME = "OpenAI"
STOP_REASONS = {"stop": "end", "tool_calls": "tool_use", "function_call": "tool_use", "length": "max_tokens"}

# /models lists every model the key can use, including ones that cannot chat.
CHAT_PREFIXES = ("gpt-", "o1", "o3", "o4", "chatgpt-")
NOT_CHAT = ("audio", "realtime", "transcribe", "tts", "image", "embedding", "instruct", "search", "moderation")


def is_chat_model(model_id: str) -> bool:
    return model_id.startswith(CHAT_PREFIXES) and not any(word in model_id for word in NOT_CHAT)


def to_openai(system: str | None, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}] if system else []
    for message in msg.checked(messages):
        role = message["role"]
        if role == "user":
            out.append({"role": "user", "content": msg.text_of(message)})
        elif role == "assistant":
            entry: dict = {"role": "assistant", "content": msg.text_of(message) or None}
            calls = msg.tool_calls_of(message)
            if calls:
                entry["tool_calls"] = [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {"name": call["name"], "arguments": json.dumps(call["input"])},
                    }
                    for call in calls
                ]
            out.append(entry)
        else:
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": str(message.get("toolCallId") or ""),
                    "content": msg.tool_content(message),
                }
            )
    return out


class OpenAiLlm(LlmService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}

    async def list_models(self, credential: KeyCredential) -> list[LlmModel]:
        key = api_key(credential)
        body = await call_llm(
            NAME, "GET", f"{BASE_URL}/models", key=key, headers=self._headers(key),
            transport=self._transport,
        )
        models = [
            m for m in body.get("data") or []
            if isinstance(m, dict) and isinstance(m.get("id"), str) and is_chat_model(m["id"])
        ]
        models.sort(key=lambda m: -int(m.get("created") or 0))  # newest first
        return [LlmModel(id=m["id"], label=m["id"]) for m in models]

    async def complete(self, credential: KeyCredential, request: LlmRequest) -> LlmReply:
        key = api_key(credential)
        payload: dict = {
            "model": check_model_id(request.model),
            "messages": to_openai(request.system, request.messages),
            # Newer models refuse `max_tokens`; this one counts reasoning too.
            "max_completion_tokens": request.max_tokens,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description") or "",
                        "parameters": t.get("parameters") or {"type": "object", "properties": {}},
                    },
                }
                for t in request.tools
            ]
        body = await call_llm(
            NAME, "POST", f"{BASE_URL}/chat/completions", key=key, headers=self._headers(key),
            json_body=payload, timeout=COMPLETE_TIMEOUT_SECONDS, transport=self._transport,
        )
        choices = body.get("choices") or []
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        message = choice.get("message") or {}
        calls = [
            ToolCall(
                id=str(call.get("id") or ""),
                name=str((call.get("function") or {}).get("name") or ""),
                input=msg.parse_arguments((call.get("function") or {}).get("arguments")),
            )
            for call in message.get("tool_calls") or []
            if isinstance(call, dict)
        ]
        usage = body.get("usage") or {}
        return LlmReply(
            text=message.get("content") or "",
            tool_calls=calls,
            stop_reason=STOP_REASONS.get(choice.get("finish_reason"), "other"),
            model=str(body.get("model") or request.model),
            usage=LlmUsage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
            ),
        )
