"""model.list and chat.complete for language model providers.

chat.complete is one model turn. It runs no tools itself: when the model
asks for one, the caller runs it and sends the result back in `messages`.
That keeps the agent loop with the caller, which already checks what each
connection may do.
"""

from __future__ import annotations

from connector_service.application import fields as f
from connector_service.application.actions import register_action
from connector_service.core.errors import ConnectorError
from connector_service.core.llm import LlmRequest
from connector_service.ports.llm_service import LlmService

CONNECTORS = ("anthropic", "openai", "gemini")
MAX_MESSAGES = 200
MAX_TOOLS = 32
MAX_TOKENS_LIMIT = 32_000
DEFAULT_MAX_TOKENS = 4096


async def list_models(llm: LlmService, credential, payload: dict):
    return await llm.list_models(credential)


def _messages(payload: dict) -> list[dict]:
    value = payload.get("messages")
    if not isinstance(value, list) or not value or len(value) > MAX_MESSAGES:
        raise ConnectorError("INVALID_INPUT", f"messages must be a list of 1 to {MAX_MESSAGES}")
    return value


def _tools(payload: dict) -> list[dict]:
    value = payload.get("tools") or []
    if not isinstance(value, list) or len(value) > MAX_TOOLS:
        raise ConnectorError("INVALID_INPUT", f"tools must be a list of at most {MAX_TOOLS}")
    for tool in value:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"]:
            raise ConnectorError("INVALID_INPUT", "every tool needs a name")
        if tool.get("parameters") is not None and not isinstance(tool["parameters"], dict):
            raise ConnectorError("INVALID_INPUT", "a tool's parameters must be an object")
    return value


def _max_tokens(payload: dict) -> int:
    value = payload.get("maxTokens")
    if value in (None, ""):
        return DEFAULT_MAX_TOKENS
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1 <= value <= MAX_TOKENS_LIMIT:
        raise ConnectorError("INVALID_INPUT", f"maxTokens must be 1 to {MAX_TOKENS_LIMIT}")
    return int(value)


def _temperature(payload: dict) -> float | None:
    value = payload.get("temperature")
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 2:
        raise ConnectorError("INVALID_INPUT", "temperature must be between 0 and 2")
    return float(value)


async def complete(llm: LlmService, credential, payload: dict):
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise ConnectorError("INVALID_INPUT", "Missing: model")
    system = payload.get("system")
    if system is not None and not isinstance(system, str):
        raise ConnectorError("INVALID_INPUT", "system must be text")
    return await llm.complete(
        credential,
        LlmRequest(
            model=model,
            messages=_messages(payload),
            system=system or None,
            tools=_tools(payload),
            max_tokens=_max_tokens(payload),
            temperature=_temperature(payload),
        ),
    )


for _connector in CONNECTORS:
    register_action(
        _connector, "model.list", list_models, writes=False, fields=[],
        returns="LlmModel", returns_many=True,
    )
    register_action(
        _connector,
        "chat.complete",
        complete,
        # It changes nothing anywhere: no Idempotency-Key needed.
        writes=False,
        fields=[
            f.text("model", required=True, note="A model id from model.list"),
            f.listing("messages", of="object", required=True, note="The conversation so far"),
            f.longtext("system", note="Instructions for the model"),
            f.listing("tools", of="object", note="Tools the model may ask to call"),
            f.number("maxTokens", note="Longest answer, in tokens"),
            f.number("temperature", note="0 to 2; leave empty for the model's default"),
        ],
        returns="LlmReply",
    )
