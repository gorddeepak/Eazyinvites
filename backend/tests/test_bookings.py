from datetime import date, datetime, timezone

import pytest
from bson import ObjectId
from pydantic import ValidationError

from app.bookings import BookingDocument

LISTING_ID = ObjectId("64b000000000000000000001")
OWNER_ID = ObjectId("64b0000000000000000000a1")
GUEST_ID = ObjectId("64b0000000000000000000b1")


def make_booking(**overrides) -> BookingDocument:
    payload = {
        "listing_id": str(LISTING_ID),
        "owner_id": str(OWNER_ID),
        "guest_id": str(GUEST_ID),
        "guest": {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "phone": "+91 98765 43210",
        },
        "check_in": "2026-11-03",
        "check_out": "2026-11-05",
        "guests": 2,
        "price_per_night": 4500,
    }
    payload.update(overrides)
    return BookingDocument(**payload)


def test_valid_booking_document_creation():
    booking = make_booking()

    assert booking.listing_id == LISTING_ID
    assert booking.owner_id == OWNER_ID
    assert booking.guest_id == GUEST_ID
    assert booking.check_in == date(2026, 11, 3)
    assert booking.check_out == date(2026, 11, 5)
    assert booking.total_nights == 2
    assert booking.guests == 2
    assert booking.currency == "INR"


def test_new_booking_defaults_to_pending_and_unpaid():
    booking = make_booking()

    assert booking.status == "pending"
    assert booking.payment_status == "unpaid"
    assert booking.responded_at is None
    assert booking.cancelled_at is None


def test_guest_snapshot_is_stored_with_the_booking():
    booking = make_booking(
        guest={
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "phone": "+91 98765 43210",
            "message": "Arriving late, around 9pm.",
        }
    )

    document = booking.to_document()

    assert document["guest"] == {
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "phone": "+91 98765 43210",
        "message": "Arriving late, around 9pm.",
    }
    assert make_booking().to_document()["guest"]["message"] is None


def test_identifiers_serialize_as_object_ids_and_strings():
    booking = make_booking(_id=str(GUEST_ID))
    document = booking.to_document()
    json_document = booking.model_dump(mode="json")

    assert booking.id == GUEST_ID
    assert document["_id"] == GUEST_ID
    assert document["listing_id"] == LISTING_ID
    assert document["owner_id"] == OWNER_ID
    assert document["guest_id"] == GUEST_ID
    assert isinstance(document["listing_id"], ObjectId)

    assert json_document["id"] == str(GUEST_ID)
    assert json_document["listing_id"] == str(LISTING_ID)
    assert json_document["owner_id"] == str(OWNER_ID)
    assert json_document["guest_id"] == str(GUEST_ID)


def test_new_booking_has_no_id_until_it_is_inserted():
    document = make_booking().to_document()

    assert "_id" not in document


def test_price_snapshot_uses_integer_rupees():
    booking = make_booking(price_per_night=4500)
    document = booking.to_document()

    assert document["price_per_night"] == 4500
    assert document["total_amount"] == 9000
    assert document["currency"] == "INR"
    assert isinstance(document["price_per_night"], int)
    assert isinstance(document["total_amount"], int)
    assert not isinstance(document["total_amount"], float)


def test_total_amount_must_match_the_price_snapshot():
    matching = make_booking(total_amount=9000)
    assert matching.total_amount == 9000

    with pytest.raises(ValidationError, match="total_amount"):
        make_booking(total_amount=8999)


def test_booking_dates_are_stored_as_date_only_strings():
    document = make_booking().to_document()

    assert document["check_in"] == "2026-11-03"
    assert document["check_out"] == "2026-11-05"
    assert document["total_nights"] == 2
    assert "T" not in document["check_in"]
    assert "T" not in document["check_out"]


@pytest.mark.parametrize(
    "check_in, check_out",
    [
        ("2026-11-03", "2026-11-03"),
        ("2026-11-05", "2026-11-03"),
    ],
)
def test_invalid_date_ordering_is_rejected(check_in, check_out):
    with pytest.raises(ValidationError, match="check_out must be later"):
        make_booking(check_in=check_in, check_out=check_out)


def test_mismatched_total_nights_is_rejected():
    assert make_booking(total_nights=2).total_nights == 2

    with pytest.raises(ValidationError, match="total_nights"):
        make_booking(total_nights=3)


@pytest.mark.parametrize(
    "status, payment_status",
    [
        ("pending", "unpaid"),
        ("confirmed", "unpaid"),
        ("confirmed", "paid"),
        ("rejected", "unpaid"),
        ("cancelled", "paid"),
    ],
)
def test_booking_and_payment_statuses_are_independent(
    status, payment_status
):
    booking = make_booking(status=status, payment_status=payment_status)

    assert booking.status == status
    assert booking.payment_status == payment_status


@pytest.mark.parametrize(
    "field, value",
    [
        ("status", "refunded"),
        ("payment_status", "refunded"),
        ("currency", "USD"),
    ],
)
def test_unknown_status_and_currency_values_are_rejected(field, value):
    with pytest.raises(ValidationError):
        make_booking(**{field: value})


def test_timestamps_default_to_utc():
    booking = make_booking()

    assert booking.created_at.tzinfo == timezone.utc
    assert booking.updated_at.tzinfo == timezone.utc
    assert booking.created_at <= booking.updated_at

    responded = datetime(2026, 11, 4, 10, 30, tzinfo=timezone.utc)
    cancelled = datetime(2026, 11, 4, 11, 0, tzinfo=timezone.utc)
    updated = make_booking(
        status="cancelled",
        payment_status="paid",
        responded_at=responded,
        cancelled_at=cancelled,
    )
    document = updated.to_document()

    assert document["responded_at"] == responded
    assert document["cancelled_at"] == cancelled


@pytest.mark.parametrize(
    "field", ["listing_id", "owner_id", "guest_id", "_id"]
)
def test_invalid_identifiers_are_rejected(field):
    with pytest.raises(ValidationError, match="ObjectId"):
        make_booking(**{field: "not-an-object-id"})


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        make_booking(unexpected="value")

    with pytest.raises(ValidationError):
        make_booking(
            guest={
                "name": "Ada Lovelace",
                "email": "ada@example.com",
                "phone": "+91 98765 43210",
                "unexpected": "value",
            }
        )


def test_document_contains_the_complete_booking_shape():
    document = make_booking().to_document()

    assert set(document) == {
        "check_in",
        "check_out",
        "total_nights",
        "listing_id",
        "owner_id",
        "guest_id",
        "guest",
        "guests",
        "price_per_night",
        "total_amount",
        "currency",
        "status",
        "payment_status",
        "created_at",
        "updated_at",
        "responded_at",
        "cancelled_at",
    }
