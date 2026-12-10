from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class OAuthCredential:
    # repr=False keeps tokens out of logs and tracebacks.
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None
    scopes: tuple[str, ...] = ()
    instance_url: str | None = None  # Salesforce only: where its API calls go
    # Which account signed in (Slack: the workspace). Kept on the connection, not with the tokens.
    account_id: str | None = None


@dataclass(frozen=True)
class KeyCredential:
    values: dict[str, str] = field(repr=False)


Credential = OAuthCredential | KeyCredential
