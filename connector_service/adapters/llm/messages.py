"""Reading the provider-neutral conversation (see `core/llm.py`)."""

from __future__ import annotations

import json

from connector_service.core.errors import ConnectorError

ROLES = ("user", "assistant", "tool")


def checked(messages: list[dict]) -> list[dict]:
    if not messages:
        raise ConnectorError("INVALID_INPUT", "messages must not be empty")
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.get("role") not in ROLES:
            raise ConnectorError(
                "INVALID_INPUT", f"messages[{index}].role must be user, assistant or tool"
            )
    return messages


def text_of(message: dict) -> str:
    value = message.get("text")
    return value if isinstance(value, str) else ""


def tool_calls_of(message: dict) -> list[dict]:
    calls = message.get("toolCalls")
    if not isinstance(calls, list):
        return []
    out = []
    for call in calls:
        if isinstance(call, dict) and isinstance(call.get("name"), str):
            out.append(
                {
                    "id": str(call.get("id") or ""),
                    "name": call["name"],
                    "input": call.get("input") if isinstance(call.get("input"), dict) else {},
                    "signature": call.get("signature") if isinstance(call.get("signature"), str) else None,
                }
            )
    return out


def tool_content(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return json.dumps(content, default=str)


def parse_arguments(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}
