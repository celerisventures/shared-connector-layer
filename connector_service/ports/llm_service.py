from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import KeyCredential
from connector_service.core.llm import LlmModel, LlmReply, LlmRequest


class LlmService(ABC):
    """A language model provider, reached with the account's own API key.

    `credential.values["api_key"]` holds the key. A refused key raises
    NEEDS_RECONNECT, so the connection is marked for attention like an
    expired OAuth token.
    """

    @abstractmethod
    async def list_models(self, credential: KeyCredential) -> list[LlmModel]: ...

    @abstractmethod
    async def complete(self, credential: KeyCredential, request: LlmRequest) -> LlmReply: ...
