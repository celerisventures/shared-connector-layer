"""Rooms the bridge already created, keyed by login and phone. Not stored in Mongo."""

from __future__ import annotations

_rooms: dict[tuple[str, str], str] = {}


def remember_portal(login_id: str, phone: str, room_id: str) -> None:
    if login_id and phone and room_id:
        _rooms[(login_id, phone)] = room_id


def portal_room(login_id: str, phone: str) -> str | None:
    return _rooms.get((login_id, phone))


def clear_portals() -> None:
    _rooms.clear()
