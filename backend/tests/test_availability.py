from datetime import date, datetime, timezone

import pytest
from bson import ObjectId
from pydantic import ValidationError

from app.availability import check_availability, unavailable_ranges

LISTING_ID = ObjectId("64b0000000000000000000c1")
OTHER_LISTING_ID = ObjectId("64b0000000000000000000c2")
OWNER_ID = ObjectId("64b0000000000000000000a1")
GUEST_ID = ObjectId("64b0000000000000000000b1")


@pytest.fixture(autouse=True)
def clean_availability_data(database):
    listing_ids = [LISTING_ID, OTHER_LISTING_ID]
    database.bookings.delete_many({"listing_id": {"$in": listing_ids}})
    database.blocked_dates.delete_many({"listing_id": {"$in": listing_ids}})
    database.availability_guards.delete_many(
        {"listing_id": {"$in": listing_ids}}
    )
    yield
    database.bookings.delete_many({"listing_id": {"$in": listing_ids}})
    database.blocked_dates.delete_many({"listing_id": {"$in": listing_ids}})
    database.availability_guards.delete_many(
        {"listing_id": {"$in": listing_ids}}
    )


def _nights(check_in: str, check_out: str) -> int:
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def insert_booking(
    database,
    check_in: str,
    check_out: str,
    status: str = "confirmed",
    listing_id: ObjectId = LISTING_ID,
) -> None:
    database.bookings.insert_one(
        {
            "listing_id": listing_id,
            "owner_id": OWNER_ID,
            "guest_id": GUEST_ID,
            "guest": {
                "name": "Private Guest",
                "email": "private@example.com",
                "phone": "+91 90000 00000",
                "message": "private message",
            },
            "check_in": check_in,
            "check_out": check_out,
            "total_nights": _nights(check_in, check_out),
            "guests": 2,
            "price_per_night": 4500,
            "total_amount": 4500 * _nights(check_in, check_out),
            "currency": "INR",
            "status": status,
            "payment_status": "paid",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
            "responded_at": None,
            "cancelled_at": None,
        }
    )


def insert_block(
    database,
    start_date: str,
    end_date: str,
    listing_id: ObjectId = LISTING_ID,
) -> None:
    database.blocked_dates.insert_one(
        {
            "listing_id": listing_id,
            "owner_id": OWNER_ID,
            "start_date": start_date,
            "end_date": end_date,
            "reason": "maintenance",
            "note": "private note",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )


def conflicts(result) -> list[tuple[date, date, str]]:
    return [
        (item.start_date, item.end_date, item.status)
        for item in result.conflicts
    ]


@pytest.mark.parametrize(
    "existing, requested",
    [
        # Exact same range.
        (("2026-11-03", "2026-11-05"), ("2026-11-03", "2026-11-05")),
        # Existing booking contained inside the requested range.
        (("2026-11-03", "2026-11-05"), ("2026-11-01", "2026-11-08")),
        # Requested range contained inside the existing booking.
        (("2026-11-01", "2026-11-10"), ("2026-11-03", "2026-11-05")),
        # Partial overlap at the beginning.
        (("2026-11-01", "2026-11-04"), ("2026-11-03", "2026-11-05")),
        # Partial overlap at the end.
        (("2026-11-04", "2026-11-07"), ("2026-11-03", "2026-11-05")),
    ],
)
def test_confirmed_booking_overlaps_block_the_stay(
    database, existing, requested
):
    insert_booking(database, *existing)

    result = check_availability(database, LISTING_ID, *requested)

    assert result.available is False
    assert conflicts(result) == [
        (
            date.fromisoformat(existing[0]),
            date.fromisoformat(existing[1]),
            "confirmed",
        )
    ]


@pytest.mark.parametrize(
    "existing, requested",
    [
        # Checkout of the existing booking is the new check-in.
        (("2026-11-03", "2026-11-05"), ("2026-11-05", "2026-11-08")),
        # Checkout of the new booking is the existing check-in.
        (("2026-11-05", "2026-11-08"), ("2026-11-03", "2026-11-05")),
    ],
)
def test_adjacent_stays_do_not_overlap(database, existing, requested):
    insert_booking(database, *existing)

    result = check_availability(database, LISTING_ID, *requested)

    assert result.available is True
    assert result.conflicts == []


def test_booking_on_another_listing_does_not_block(database):
    insert_booking(
        database, "2026-11-03", "2026-11-05", listing_id=OTHER_LISTING_ID
    )

    result = check_availability(
        database, LISTING_ID, "2026-11-03", "2026-11-05"
    )

    assert result.available is True


@pytest.mark.parametrize(
    "status, blocks",
    [
        ("confirmed", True),
        ("pending", False),
        ("rejected", False),
        ("cancelled", False),
    ],
)
def test_only_confirmed_bookings_block_availability(database, status, blocks):
    insert_booking(database, "2026-11-03", "2026-11-05", status=status)

    result = check_availability(
        database, LISTING_ID, "2026-11-03", "2026-11-05"
    )

    assert result.available is (not blocks)


def test_overlapping_manual_block_prevents_the_stay(database):
    insert_block(database, "2026-11-04", "2026-11-06")

    result = check_availability(
        database, LISTING_ID, "2026-11-03", "2026-11-05"
    )

    assert result.available is False
    assert conflicts(result) == [
        (date(2026, 11, 4), date(2026, 11, 6), "blocked")
    ]


def test_adjacent_manual_block_does_not_prevent_the_stay(database):
    insert_block(database, "2026-11-05", "2026-11-08")

    result = check_availability(
        database, LISTING_ID, "2026-11-03", "2026-11-05"
    )

    assert result.available is True


def test_checkout_equal_to_blocked_start_remains_valid(database):
    insert_block(database, "2026-11-05", "2026-11-08")

    result = check_availability(
        database, LISTING_ID, "2026-11-03", "2026-11-05"
    )

    assert result.available is True


def test_multiple_blocked_ranges_are_handled(database):
    insert_block(database, "2026-11-10", "2026-11-12")
    insert_block(database, "2026-11-03", "2026-11-05")

    result = check_availability(
        database, LISTING_ID, "2026-11-01", "2026-11-20"
    )

    assert result.available is False
    assert conflicts(result) == [
        (date(2026, 11, 3), date(2026, 11, 5), "blocked"),
        (date(2026, 11, 10), date(2026, 11, 12), "blocked"),
    ]


def test_confirmed_booking_and_manual_block_are_both_reported(database):
    insert_booking(database, "2026-11-05", "2026-11-08")
    insert_block(database, "2026-11-15", "2026-11-18")

    result = check_availability(
        database, LISTING_ID, "2026-11-01", "2026-12-01"
    )

    assert result.available is False
    assert conflicts(result) == [
        (date(2026, 11, 5), date(2026, 11, 8), "confirmed"),
        (date(2026, 11, 15), date(2026, 11, 18), "blocked"),
    ]


def test_unavailable_ranges_outside_the_window_are_excluded(database):
    insert_booking(database, "2026-10-01", "2026-10-05")
    insert_block(database, "2026-12-01", "2026-12-05")

    result = check_availability(
        database, LISTING_ID, "2026-11-01", "2026-11-10"
    )

    assert result.available is True
    assert result.conflicts == []


def test_partially_overlapping_range_keeps_its_stored_boundaries(database):
    insert_booking(database, "2026-10-30", "2026-11-02")

    ranges = unavailable_ranges(
        database, LISTING_ID, "2026-11-01", "2026-11-10"
    )

    assert [(item.start_date, item.end_date) for item in ranges] == [
        (date(2026, 10, 30), date(2026, 11, 2))
    ]


def test_pending_booking_is_ignored_when_a_block_exists(database):
    insert_booking(database, "2026-11-03", "2026-11-05", status="pending")
    insert_block(database, "2026-11-10", "2026-11-12")

    result = check_availability(
        database, LISTING_ID, "2026-11-01", "2026-11-20"
    )

    assert conflicts(result) == [
        (date(2026, 11, 10), date(2026, 11, 12), "blocked")
    ]


def test_unavailable_ranges_contain_only_public_fields(database):
    insert_booking(database, "2026-11-03", "2026-11-05")

    ranges = unavailable_ranges(
        database, LISTING_ID, "2026-11-01", "2026-11-10"
    )

    assert len(ranges) == 1
    assert set(ranges[0].model_dump()) == {"start_date", "end_date", "status"}
    assert "Private Guest" not in str(ranges[0].model_dump())
    assert "private@example.com" not in str(ranges[0].model_dump())


@pytest.mark.parametrize(
    "check_in, check_out",
    [
        ("2026-11-05", "2026-11-03"),
        ("2026-11-03", "2026-11-03"),
        ("2026-11-03T00:00:00Z", "2026-11-05"),
        ("11/03/2026", "2026-11-05"),
    ],
)
def test_check_availability_validates_the_requested_range(
    database, check_in, check_out
):
    with pytest.raises(ValidationError):
        check_availability(database, LISTING_ID, check_in, check_out)
