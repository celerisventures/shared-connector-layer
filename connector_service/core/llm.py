"""Language models: what a model call takes and returns, the same for every provider.

A conversation is a list of plain messages, so the caller (the workflow
engine) can keep it between calls and add tool results without knowing which
provider it talks to:

    {"role": "user", "text": "..."}
    {"role": "assistant", "text": "...", "toolCalls": [{"id", "name", "input"}]}
    {"role": "tool", "toolCallId": "...", "name": "...", "content": "...", "isError": false}

A tool is `{"name", "description", "parameters"}`, where `parameters` is a
small JSON Schema object (types, properties, required, items).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LlmModel:
    id: str
    label: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict
    # Opaque provider data to send back with this call on the next turn
    # (Gemini's thought signature). Callers keep it as they got it.
    signature: str | None = None


@dataclass(frozen=True)
class LlmUsage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class LlmReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    # "end" (finished), "tool_use" (wants tool results), "max_tokens", or "other".
    stop_reason: str = "end"
    model: str = ""
    usage: LlmUsage = field(default_factory=LlmUsage)


@dataclass(frozen=True)
class LlmRequest:
    model: str
    messages: list[dict]
    system: str | None = None
    tools: list[dict] = field(default_factory=list)
    max_tokens: int = 1024
    temperature: float | None = None
