"""How an action's inputs are declared.

An action states its inputs once, here, next to the handler that reads them.
The catalog serves them, so a caller builds a form or a tool definition
without a second list to keep in step.

`required=True` is the same requirement `run_action` enforces: the registry
derives `Action.required` from these, so the two cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass

# What a value looks like to whoever is filling it in.
FIELD_TYPES = (
    "text",
    "longtext",
    "number",
    "boolean",
    "datetime",
    "list",
    "file",
    "object",
)


@dataclass(frozen=True)
class Field:
    name: str
    type: str = "text"
    required: bool = False
    of: str | None = None  # item type, for a list
    note: str | None = None  # one line for the person filling it in

    def __post_init__(self) -> None:
        if self.type not in FIELD_TYPES:
            raise ValueError(f"Field '{self.name}': unknown type '{self.type}'")
        if self.of is not None and self.type != "list":
            raise ValueError(f"Field '{self.name}': 'of' only applies to a list")

    def as_json(self) -> dict:
        out: dict = {"type": self.type}
        if self.required:
            out["required"] = True
        if self.of:
            out["of"] = {"type": self.of}
        if self.note:
            out["note"] = self.note
        return out


def text(name: str, *, required: bool = False, note: str | None = None) -> Field:
    return Field(name, "text", required, note=note)


def longtext(name: str, *, required: bool = False, note: str | None = None) -> Field:
    return Field(name, "longtext", required, note=note)


def number(name: str, *, required: bool = False, note: str | None = None) -> Field:
    return Field(name, "number", required, note=note)


def boolean(name: str, *, required: bool = False, note: str | None = None) -> Field:
    return Field(name, "boolean", required, note=note)


def datetime_(name: str, *, required: bool = False, note: str | None = None) -> Field:
    return Field(name, "datetime", required, note=note)


def listing(
    name: str, *, of: str = "text", required: bool = False, note: str | None = None
) -> Field:
    return Field(name, "list", required, of=of, note=note)


def file(name: str, *, required: bool = False, note: str | None = None) -> Field:
    return Field(name, "file", required, note=note)


def page_token(name: str = "pageToken") -> Field:
    return Field(name, "text", note="Carry over from the previous page's next_page_token")


def limit(name: str = "limit") -> Field:
    return Field(name, "number", note="How many to return at most")
