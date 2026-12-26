"""Google Gemini as an LlmService, over the Generative Language API."""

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
from connector_service.core.errors import ConnectorError
from connector_service.core.llm import LlmModel, LlmReply, LlmRequest, LlmUsage, ToolCall
from connector_service.ports.llm_service import LlmService

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
NAME = "Gemini"
NOT_CHAT = ("embedding", "tts", "image", "aqa")


def to_gemini(messages: list[dict]) -> list[dict]:
    """Gemini says "model" for the assistant; tool results go back as a user turn."""
    out: list[dict] = []

    def add(role: str, parts: list[dict]) -> None:
        if not parts:
            return
        if out and out[-1]["role"] == role:
            out[-1]["parts"].extend(parts)
        else:
            out.append({"role": role, "parts": parts})

    names: dict[str, str] = {}
    for message in msg.checked(messages):
        role = message["role"]
        if role == "user":
            add("user", [{"text": msg.text_of(message) or " "}])
        elif role == "assistant":
            parts: list[dict] = []
            if msg.text_of(message):
                parts.append({"text": msg.text_of(message)})
            for call in msg.tool_calls_of(message):
                names[call["id"]] = call["name"]
                part: dict = {"functionCall": {"name": call["name"], "args": call["input"]}}
                if call["signature"]:
                    part["thoughtSignature"] = call["signature"]
                parts.append(part)
            add("model", parts)
        else:
            call_id = str(message.get("toolCallId") or "")
            name = message.get("name") or names.get(call_id) or "tool"
            key = "error" if message.get("isError") else "result"
            add(
                "user",
                [{"functionResponse": {"name": name, "response": {key: msg.tool_content(message)}}}],
            )
    return out


def _declaration(tool: dict) -> dict:
    out = {"name": tool["name"], "description": tool.get("description") or ""}
    parameters = tool.get("parameters") or {}
    # A tool without inputs leaves `parameters` out: Gemini refuses an empty object.
    if parameters.get("properties"):
        out["parameters"] = parameters
    return out


class GeminiLlm(LlmService):
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def _headers(self, key: str) -> dict[str, str]:
        return {"x-goog-api-key": key}

    async def list_models(self, credential: KeyCredential) -> list[LlmModel]:
        key = api_key(credential)
        body = await call_llm(
            NAME, "GET", f"{BASE_URL}/models", key=key, headers=self._headers(key),
            params={"pageSize": 200}, transport=self._transport,
        )
        out = []
        for m in body.get("models") or []:
            if not isinstance(m, dict) or not isinstance(m.get("name"), str):
                continue
            model_id = m["name"].removeprefix("models/")
            if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                continue
            if "gemini" not in model_id or any(word in model_id for word in NOT_CHAT):
                continue
            out.append(LlmModel(id=model_id, label=m.get("displayName") or model_id))
        return out

    async def complete(self, credential: KeyCredential, request: LlmRequest) -> LlmReply:
        key = api_key(credential)
        model = check_model_id(request.model).removeprefix("models/")
        config: dict = {"maxOutputTokens": request.max_tokens}
        if request.temperature is not None:
            config["temperature"] = request.temperature
        payload: dict = {"contents": to_gemini(request.messages), "generationConfig": config}
        if request.system:
            payload["systemInstruction"] = {"parts": [{"text": request.system}]}
        if request.tools:
            payload["tools"] = [{"functionDeclarations": [_declaration(t) for t in request.tools]}]
        body = await call_llm(
            NAME, "POST", f"{BASE_URL}/models/{model}:generateContent", key=key,
            headers=self._headers(key), json_body=payload, timeout=COMPLETE_TIMEOUT_SECONDS,
            transport=self._transport,
        )
        candidates = body.get("candidates") or []
        if not candidates or not isinstance(candidates[0], dict):
            raise ConnectorError("PROVIDER_ERROR", "Gemini gave no answer (the prompt may have been blocked)")
        candidate = candidates[0]
        texts, calls = [], []
        for part in (candidate.get("content") or {}).get("parts") or []:
            if not isinstance(part, dict) or part.get("thought"):
                continue
            if isinstance(part.get("text"), str):
                texts.append(part["text"])
            call = part.get("functionCall")
            if isinstance(call, dict):
                calls.append(
                    ToolCall(
                        id=str(call.get("id") or f"call_{len(calls) + 1}"),
                        name=str(call.get("name") or ""),
                        input=call.get("args") if isinstance(call.get("args"), dict) else {},
                        signature=part.get("thoughtSignature"),
                    )
                )
        finish = candidate.get("finishReason")
        stop = "tool_use" if calls else "max_tokens" if finish == "MAX_TOKENS" else "end" if finish == "STOP" else "other"
        usage = body.get("usageMetadata") or {}
        return LlmReply(
            text="".join(texts),
            tool_calls=calls,
            stop_reason=stop,
            model=str(body.get("modelVersion") or model),
            usage=LlmUsage(
                input_tokens=int(usage.get("promptTokenCount") or 0),
                output_tokens=int(usage.get("candidatesTokenCount") or 0),
            ),
        )
