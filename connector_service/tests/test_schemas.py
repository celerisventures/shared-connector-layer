"""The derived output schemas, and the inputs an action declares."""

from __future__ import annotations

import base64
import hashlib

import pytest

from connector_service.adapters.metadata_store.memory_metadata_store import MemoryMetadataStore
from connector_service.adapters.secret_resolver.encrypted_secret_resolver import (
    EncryptedSecretResolver,
)
from connector_service.app import create_app
from connector_service.application.actions import ActionRegistry
from connector_service.application.catalog import _action_json, types_for
from connector_service.application.fields import Field, listing, text
from connector_service.application.schemas import derive_types, referenced_types
from connector_service.config.settings import load_settings

PRODUCT = "schemas-secret-for-tests"


async def _handler(_adapter, _credential, _payload):  # pragma: no cover - never run
    return None


def make_client():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "PRODUCTS": f"acme:{hashlib.sha256(PRODUCT.encode()).hexdigest()}",
            "USE_FAKE_ADAPTERS": "true",
            "PUBLIC_BASE_URL": "https://tunnel.example",
            "ALLOWED_RETURN_URLS": "https://product.example/done",
        }
    )
    store = MemoryMetadataStore()
    secrets = EncryptedSecretResolver(store, base64.b64encode(b"k" * 32).decode())
    return create_app(settings, store=store, secrets=secrets).test_client()


def headers():
    return {"Authorization": f"Bearer {PRODUCT}"}


# derive_types


def test_every_domain_contributes_its_result_types():
    types = derive_types()
    for name in ("EmailMessage", "Contact", "CalendarEvent", "DriveFile", "Issue"):
        assert name in types, name
    assert {types[n]["domain"] for n in ("EmailMessage", "Contact")} == {"email", "crm"}


def test_field_types_match_the_dataclass():
    fields = derive_types()["EmailMessage"]["fields"]
    # The names are the dataclass names, because `asdict` is what is sent.
    assert fields["subject"] == {"type": "text"}
    assert fields["received_at"] == {"type": "datetime"}
    assert fields["unread"] == {"type": "boolean"}
    assert fields["to"] == {"type": "list", "of": {"type": "text"}}
    # `html: str | None` keeps its type and is marked nullable.
    assert fields["html"] == {"type": "text", "nullable": True}
    # A nested dataclass is referred to, not inlined.
    assert fields["attachments"] == {
        "type": "list",
        "of": {"type": "object", "ref": "Attachment"},
    }


def test_a_derived_type_describes_what_the_service_actually_sends():
    """The catalog and a real result agree on the field names."""
    client = make_client()
    made = client.post("/v1/connections/fake", headers=headers(), json={"connector": "gmail"})
    connection_id = made.get_json()["data"]["id"]
    got = client.post(
        f"/v1/connections/{connection_id}/actions/email.get",
        headers=headers(),
        json={"messageId": "FAKE-M3"},
    )
    sent = got.get_json()["data"]
    described = derive_types()["EmailMessage"]["fields"]
    assert set(sent) == set(described)


# referenced_types


def test_only_the_types_that_are_reachable_are_included():
    known = derive_types()
    wanted = referenced_types(["EmailMessage"], known)
    assert "Attachment" in wanted  # reached through EmailMessage.attachments
    assert "Contact" not in wanted


def test_an_unknown_root_is_ignored():
    assert referenced_types(["NoSuchType"], derive_types()) == {}


# declared inputs


def test_required_comes_from_the_fields():
    registry = ActionRegistry()
    registry.register_action(
        "gmail",
        "email.send",
        _handler,
        writes=True,
        fields=[text("subject", required=True), text("cc")],
    )
    assert registry.get("gmail", "email.send").required == ("subject",)


def test_required_that_disagrees_with_the_fields_is_refused():
    registry = ActionRegistry()
    with pytest.raises(ValueError, match="does not match"):
        registry.register_action(
            "gmail",
            "email.send",
            _handler,
            writes=True,
            required=["cc"],
            fields=[text("subject", required=True)],
        )


def test_a_duplicate_field_name_is_refused():
    registry = ActionRegistry()
    with pytest.raises(ValueError, match="duplicate field"):
        registry.register_action(
            "gmail", "x", _handler, writes=False, fields=[text("a"), text("a")]
        )


def test_returns_many_without_a_type_is_refused():
    registry = ActionRegistry()
    with pytest.raises(ValueError, match="returns_many needs returns"):
        registry.register_action("gcalendar", "x", _handler, writes=False, returns_many=True)


def test_a_field_of_an_unknown_type_is_refused():
    with pytest.raises(ValueError, match="unknown type"):
        Field("x", "colour")


def test_of_outside_a_list_is_refused():
    with pytest.raises(ValueError, match="only applies to a list"):
        Field("x", "text", of="text")


# what the catalog says


def test_an_action_that_takes_nothing_still_says_so():
    """`input: {}` means "takes nothing"; a missing `input` means "not said yet"."""
    registry = ActionRegistry()
    registry.register_action("gcalendar", "takes.nothing", _handler, writes=False, fields=[])
    registry.register_action("gcalendar", "not.described", _handler, writes=False)

    takes_nothing = _action_json("takes.nothing", registry.get("gcalendar", "takes.nothing"))
    not_described = _action_json("not.described", registry.get("gcalendar", "not.described"))
    assert takes_nothing["input"] == []
    assert "input" not in not_described
    assert "output" not in not_described


def test_a_list_result_is_described_as_a_list():
    registry = ActionRegistry()
    registry.register_action(
        "gcalendar",
        "calendar.listCalendars",
        _handler,
        writes=False,
        returns="CalendarRef",
        returns_many=True,
        fields=[],
    )
    out = _action_json("calendar.listCalendars", registry.get("gcalendar", "calendar.listCalendars"))
    assert out["output"] == {
        "type": "list",
        "of": {"type": "object", "ref": "CalendarRef"},
    }


def test_a_result_with_no_named_type_is_not_given_a_ref():
    registry = ActionRegistry()
    registry.register_action("gdrive", "drive.delete", _handler, writes=True, returns="object")
    out = _action_json("drive.delete", registry.get("gdrive", "drive.delete"))
    assert out["output"] == {"type": "object"}


def test_a_list_field_carries_its_item_type():
    registry = ActionRegistry()
    registry.register_action(
        "gmail", "email.send", _handler, writes=True, fields=[listing("to", of="text")]
    )
    out = _action_json("email.send", registry.get("gmail", "email.send"))
    assert out["input"] == [{"name": "to", "type": "list", "of": {"type": "text"}}]


def test_the_declared_order_of_the_fields_is_kept():
    """A list, so the order a form shows the fields in survives JSON."""
    registry = ActionRegistry()
    registry.register_action(
        "gmail",
        "email.send",
        _handler,
        writes=True,
        fields=[text("to", required=True), text("subject"), text("cc")],
    )
    out = _action_json("email.send", registry.get("gmail", "email.send"))
    assert [field["name"] for field in out["input"]] == ["to", "subject", "cc"]


def test_types_for_collects_what_the_listed_actions_return():
    listing_ = [
        {
            "id": "gmail",
            "actions": [
                {"name": "email.get", "output": {"type": "object", "ref": "EmailMessage"}},
                {"name": "drive.delete", "output": {"type": "object"}},
                {"name": "not.described"},
            ],
        }
    ]
    types = types_for(listing_)
    assert set(types) == {"EmailMessage", "Attachment"}
