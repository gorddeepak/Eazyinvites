from datetime import date, timezone

import pytest
from bson import ObjectId
from pydantic import ValidationError

from app.blocked_dates import BlockedDateDocument

LISTING_ID = ObjectId("64b000000000000000000001")
OWNER_ID = ObjectId("64b0000000000000000000a1")


def make_blocked_date(**overrides) -> BlockedDateDocument:
    payload = {
        "listing_id": str(LISTING_ID),
        "owner_id": str(OWNER_ID),
        "start_date": "2026-11-03",
        "end_date": "2026-11-05",
        "reason": "maintenance",
    }
    payload.update(overrides)
    return BlockedDateDocument(**payload)


def test_valid_blocked_date_document():
    blocked = make_blocked_date()

    assert blocked.listing_id == LISTING_ID
    assert blocked.owner_id == OWNER_ID
    assert blocked.start_date == date(2026, 11, 3)
    assert blocked.end_date == date(2026, 11, 5)
    assert blocked.reason == "maintenance"
    assert blocked.note is None
    assert blocked.created_at.tzinfo == timezone.utc
    assert blocked.updated_at.tzinfo == timezone.utc


def test_blocked_dates_are_stored_as_date_only_strings():
    document = make_blocked_date().to_document()

    assert document["start_date"] == "2026-11-03"
    assert document["end_date"] == "2026-11-05"
    assert "T" not in document["start_date"]
    assert "T" not in document["end_date"]


def test_blocked_date_identifiers_serialize_as_object_ids_and_strings():
    blocked = make_blocked_date(_id=str(LISTING_ID))
    document = blocked.to_document()
    json_document = blocked.model_dump(mode="json")

    assert blocked.id == LISTING_ID
    assert document["_id"] == LISTING_ID
    assert document["listing_id"] == LISTING_ID
    assert document["owner_id"] == OWNER_ID
    assert isinstance(document["listing_id"], ObjectId)

    assert json_document["id"] == str(LISTING_ID)
    assert json_document["listing_id"] == str(LISTING_ID)
    assert json_document["owner_id"] == str(OWNER_ID)


def test_new_blocked_date_has_no_id_until_it_is_inserted():
    assert "_id" not in make_blocked_date().to_document()


@pytest.mark.parametrize(
    "start_date, end_date",
    [
        ("2026-11-03", "2026-11-03"),
        ("2026-11-05", "2026-11-03"),
    ],
)
def test_invalid_blocked_range_is_rejected(start_date, end_date):
    with pytest.raises(ValidationError, match="end_date must be later"):
        make_blocked_date(start_date=start_date, end_date=end_date)


@pytest.mark.parametrize(
    "reason",
    ["maintenance", "personal", "external_booking", "other"],
)
def test_supported_reasons_are_accepted(reason):
    blocked = make_blocked_date(reason=reason)

    assert blocked.reason == reason
    assert blocked.to_document()["reason"] == reason


def test_unknown_reason_is_rejected():
    with pytest.raises(ValidationError):
        make_blocked_date(reason="renovation")


def test_optional_note_is_stored_when_provided():
    blocked = make_blocked_date(note="Painting the bedrooms.")

    assert blocked.to_document()["note"] == "Painting the bedrooms."
    assert make_blocked_date().to_document()["note"] is None


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        make_blocked_date(unexpected="value")


def test_invalid_identifiers_are_rejected():
    for field in ["listing_id", "owner_id", "_id"]:
        with pytest.raises(ValidationError, match="ObjectId"):
            make_blocked_date(**{field: "not-an-object-id"})


def test_document_contains_the_complete_blocked_date_shape():
    document = make_blocked_date().to_document()

    assert set(document) == {
        "start_date",
        "end_date",
        "listing_id",
        "owner_id",
        "reason",
        "note",
        "created_at",
        "updated_at",
    }
