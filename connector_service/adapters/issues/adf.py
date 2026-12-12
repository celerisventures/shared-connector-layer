"""Plain text <-> Atlassian Document Format, which Jira uses for long text."""

from __future__ import annotations

import re

_INLINE = {"text", "hardBreak", "mention", "emoji", "inlineCard", "status", "date"}


def to_adf(text: str) -> dict:
    """Blank lines split paragraphs; single newlines become line breaks."""
    paragraphs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip("\n")):
        content: list[dict] = []
        for index, line in enumerate(block.split("\n")):
            if index:
                content.append({"type": "hardBreak"})
            if line:  # an empty text node is not allowed
                content.append({"type": "text", "text": line})
        if content:
            paragraphs.append({"type": "paragraph", "content": content})
    return {"type": "doc", "version": 1, "content": paragraphs}


def _render(node) -> str:
    if not isinstance(node, dict):
        return ""
    kind = node.get("type")
    attrs = node.get("attrs") or {}
    if kind == "text":
        return str(node.get("text", ""))
    if kind == "hardBreak":
        return "\n"
    if kind in _INLINE:
        return str(attrs.get("text") or attrs.get("url") or "")
    children = [c for c in node.get("content") or [] if isinstance(c, dict)]
    if kind == "tableRow":
        return "\t".join(_render(c) for c in children)
    if all(c.get("type") in _INLINE for c in children):
        text = "".join(_render(c) for c in children)
    else:
        text = ""
        previous = None
        for child in children:
            part = _render(child)
            if not part:
                continue
            if previous is not None:
                # A blank line between paragraphs, so text survives a round trip.
                both = previous == "paragraph" and child.get("type") == "paragraph"
                text += "\n\n" if both and kind == "doc" else "\n"
            text += part
            previous = child.get("type")
    return f"- {text}" if kind == "listItem" else text


def from_adf(node: dict | None) -> str | None:
    return _render(node) or None
