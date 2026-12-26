"""Anthropic (Claude) as an LlmService, over the Messages API."""

from __future__ import annotations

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

BASE_URL = "https://api.anthropic.com/v1"
VERSION = "2023-06-01"
NAME = "Anthropic"
STOP_REASONS = {"end_turn": "end", "stop_sequence": "end", "tool_use": "tool_use", "max_tokens": "max_tokens"}


def _headers(key: str) -> dict[str, str]:
    return {"x-api-key": key, "anthropic-version": VERSION}


def to_anthropic(messages: list[dict]) -> list[dict]:
    """Tool results go back as a user turn; turns of one role are merged."""
    out: list[dict] = []

    def add(role: str, blocks: list[dict]) -> None:
        if not blocks:
            return
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": blocks})

    for message in msg.checked(messages):
        role = message["role"]
        if role == "user":
            add("user", [{"type": "text", "text": msg.text_of(message) or " "}])
        elif role == "assistant":
            blocks = []
            if msg.text_of(message):
                blocks.append({"type": "text", "text": msg.text_of(message)})
            for call in msg.tool_calls_of(message):
                blocks.append(
                    {"type": "tool_use", "id": call["id"], "name": call["name"], "input": call["input"]}
                )
            add("assistant", blocks)
        else:
            add(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": str(message.get("toolCallId") or ""),
                        "content": msg.tool_content(message),
                        "is_error": bool(message.get("isError")),
                    }
                ],
            )
    return out


class AnthropicLlm(LlmService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def list_models(self, credential: KeyCredential) -> list[LlmModel]:
        key = api_key(credential)
        body = await call_llm(
            NAME, "GET", f"{BASE_URL}/models", key=key, headers=_headers(key),
            params={"limit": 100}, transport=self._transport,
        )
        return [
            LlmModel(id=m["id"], label=m.get("display_name") or m["id"])
            for m in body.get("data") or []
            if isinstance(m, dict) and isinstance(m.get("id"), str)
        ]

    async def complete(self, credential: KeyCredential, request: LlmRequest) -> LlmReply:
        key = api_key(credential)
        payload: dict = {
            "model": check_model_id(request.model),
            "max_tokens": request.max_tokens,
            "messages": to_anthropic(request.messages),
        }
        if request.system:
            payload["system"] = request.system
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = [
                {
                    "name": t["name"],
                    "description": t.get("description") or "",
                    "input_schema": t.get("parameters") or {"type": "object", "properties": {}},
                }
                for t in request.tools
            ]
        body = await call_llm(
            NAME, "POST", f"{BASE_URL}/messages", key=key, headers=_headers(key),
            json_body=payload, timeout=COMPLETE_TIMEOUT_SECONDS, transport=self._transport,
        )
        texts, calls = [], []
        for block in body.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                texts.append(block.get("text") or "")
            elif block.get("type") == "tool_use":
                calls.append(
                    ToolCall(
                        id=str(block.get("id") or ""),
                        name=str(block.get("name") or ""),
                        input=block.get("input") if isinstance(block.get("input"), dict) else {},
                    )
                )
        usage = body.get("usage") or {}
        return LlmReply(
            text="".join(texts),
            tool_calls=calls,
            stop_reason=STOP_REASONS.get(body.get("stop_reason"), "other"),
            model=str(body.get("model") or request.model),
            usage=LlmUsage(
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
            ),
        )
