"""A made-up model for fake mode and tests. Answers are predictable.

- With a `final_answer` tool and no tool results yet: calls it, filling every
  property with "fake <name>".
- After tool results: says how many it got.
- Otherwise: echoes the start of the last user message.
"""

from __future__ import annotations

from connector_service.adapters.llm import messages as msg
from connector_service.adapters.llm.llm_http import check_model_id
from connector_service.core.llm import LlmModel, LlmReply, LlmRequest, LlmUsage, ToolCall
from connector_service.ports.llm_service import LlmService

MODELS = [LlmModel(id="fake-small", label="Fake small"), LlmModel(id="fake-large", label="Fake large")]


class FakeLlm(LlmService):
    async def list_models(self, credential) -> list[LlmModel]:
        return list(MODELS)

    async def complete(self, credential, request: LlmRequest) -> LlmReply:
        check_model_id(request.model)
        messages = msg.checked(request.messages)
        results = [m for m in messages if m["role"] == "tool"]
        usage = LlmUsage(input_tokens=10 * len(messages), output_tokens=5)
        final = next((t for t in request.tools if t.get("name") == "final_answer"), None)
        if final and not results:
            properties = (final.get("parameters") or {}).get("properties") or {}
            return LlmReply(
                text="",
                tool_calls=[ToolCall(id="fake-call-1", name="final_answer", input={k: f"fake {k}" for k in properties})],
                stop_reason="tool_use",
                model=request.model,
                usage=usage,
            )
        if results:
            return LlmReply(text=f"Done after {len(results)} tool result(s).", model=request.model, usage=usage)
        last = next((m for m in reversed(messages) if m["role"] == "user"), {})
        return LlmReply(text=f"Fake reply to: {msg.text_of(last)[:80]}", model=request.model, usage=usage)
