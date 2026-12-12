from __future__ import annotations

from abc import ABC, abstractmethod

from connector_service.core.credentials import OAuthCredential


class OAuthService(ABC):
    """The provider-specific half of an OAuth sign-in."""

    uses_pkce: bool = True
    # True if one sign-in can cover several sites: exchange_code then takes site_url.
    takes_site: bool = False

    @abstractmethod
    def authorization_url(self, state: str, redirect_uri: str, code_challenge: str | None) -> str: ...

    @abstractmethod
    async def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None
    ) -> tuple[OAuthCredential, str]:
        """Returns the credential and a label for the account, e.g. a workspace name."""

    @abstractmethod
    async def refresh(self, credential: OAuthCredential) -> OAuthCredential: ...

    @abstractmethod
    async def revoke(self, credential: OAuthCredential) -> None: ...
