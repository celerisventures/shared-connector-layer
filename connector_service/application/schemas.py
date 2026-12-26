"""Output schemas, derived from the dataclasses in `core/`.

The shape of every action's result is already written down once, as a frozen
dataclass. `api/responses/envelope.py` turns those into JSON with `asdict`, so
the field names on the wire are the dataclass field names. Reading the
dataclasses is therefore the only way to describe a result that cannot drift
from what is actually sent.

Nothing here is hand-written per action: add a field to a dataclass and the
catalog gains it. `derive_types()` is called once at start-up.
"""

from __future__ import annotations

import dataclasses
import importlib
import types as pytypes
import typing
from datetime import date, datetime

# core modules holding result dataclasses, by the domain they belong to.
DOMAIN_MODULES = {
    "email": "email",
    "chat": "chat",
    "crm": "crm",
    "calendar": "calendar",
    "files": "drive",
    "issues": "issues",
    "messaging": "messaging",
    "llm": "llm",
}

_SCALARS = {
    str: "text",
    int: "number",
    float: "number",
    bool: "boolean",
    datetime: "datetime",
    date: "date",
    bytes: "file",
}


def _describe(annotation: typing.Any) -> dict:
    """One field's type, as the catalog states it."""
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)

    # `X | None` and Optional[X]: carry the nullability, describe the rest.
    if origin is typing.Union or origin is pytypes.UnionType:
        present = [a for a in args if a is not type(None)]
        if len(present) == 1:
            return {**_describe(present[0]), "nullable": True}
        return {"type": "any", "nullable": True}

    if origin in (list, tuple, set, frozenset):
        inner = _describe(args[0]) if args else {"type": "any"}
        return {"type": "list", "of": inner}

    if origin is dict:
        return {"type": "object"}

    if dataclasses.is_dataclass(annotation) and isinstance(annotation, type):
        return {"type": "object", "ref": annotation.__name__}

    if annotation in _SCALARS:
        return {"type": _SCALARS[annotation]}

    if isinstance(annotation, type) and issubclass(annotation, str):
        return {"type": "text"}  # str subclasses, e.g. a StrEnum

    return {"type": "any"}


def _fields_of(model: type) -> dict:
    # get_type_hints resolves the string annotations left by
    # `from __future__ import annotations`.
    hints = typing.get_type_hints(model)
    return {
        field.name: _describe(hints[field.name])
        for field in dataclasses.fields(model)
        if field.name in hints
    }


def derive_types() -> dict[str, dict]:
    """Every result dataclass in `core/`, by name.

    Flat, with nested shapes referred to by `ref`, so a caller resolves a
    nested field without fetching anything else.
    """
    out: dict[str, dict] = {}
    for domain, module_name in DOMAIN_MODULES.items():
        module = importlib.import_module(f"connector_service.core.{module_name}")
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and dataclasses.is_dataclass(value)
                and value.__module__ == module.__name__
            ):
                out[value.__name__] = {
                    "domain": domain,
                    "fields": _fields_of(value),
                }
    return out


def referenced_types(roots: typing.Iterable[str], known: dict[str, dict]) -> dict[str, dict]:
    """`roots` and every type they reach through `ref`."""
    wanted: dict[str, dict] = {}
    stack = [name for name in roots if name]
    while stack:
        name = stack.pop()
        if name in wanted or name not in known:
            continue
        wanted[name] = known[name]
        for spec in known[name]["fields"].values():
            inner = spec.get("of", spec)
            ref = inner.get("ref")
            if ref and ref not in wanted:
                stack.append(ref)
    return wanted
