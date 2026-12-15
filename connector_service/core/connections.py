from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Scope:
    """The calling product. Its own customers stay in that product."""

    product_id: str


@dataclass(frozen=True)
class Connection:
    id: str
    scope: Scope
    connector: str
    status: str  # "connected", "needs_attention" or "disconnected"
    account_label: str
    created_at: datetime
    reference: str | None = None  # the product's own note, e.g. which customer
    account_id: str | None = None  # the provider's id for the account
    status_reason: str = ""


@dataclass(frozen=True)
class IdempotencyRecord:
    state: str  # "new", "running", "done", "unknown" or "conflict"
    result: dict | None = None
