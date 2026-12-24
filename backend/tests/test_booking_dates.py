from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from app.booking_dates import (
    BookingCreate,
    BlockedDateCreate,
    nights_between,
    occupied_nights,
)


def test_booking_occupies_half_open_nights():
    booking = BookingCreate(check_in="2026-11-03", check_out="2026-11-05")

    assert booking.check_in == date(2026, 11, 3)
    assert booking.check_out == date(2026, 11, 5)
    assert booking.total_nights == 2
    assert occupied_nights(booking.check_in, booking.check_out) == (
        date(2026, 11, 3),
        date(2026, 11, 4),
    )
    assert date(2026, 11, 5) not in occupied_nights(
        booking.check_in, booking.check_out
    )


def test_booking_rejects_zero_night_and_reversed_ranges():
    for check_in, check_out in [
        ("2026-11-03", "2026-11-03"),
        ("2026-11-05", "2026-11-03"),
    ]:
        with pytest.raises(ValidationError):
            BookingCreate(check_in=check_in, check_out=check_out)


def test_total_nights_is_derived_and_mismatches_are_rejected():
    booking = BookingCreate(check_in="2026-11-03", check_out="2026-11-05")
    assert booking.total_nights == 2

    matching = BookingCreate(
        check_in="2026-11-03", check_out="2026-11-05", total_nights=2
    )
    assert matching.total_nights == 2

    with pytest.raises(ValidationError):
        BookingCreate(
            check_in="2026-11-03", check_out="2026-11-05", total_nights=3
        )


def test_booking_document_uses_date_only_strings():
    document = BookingCreate(
        check_in="2026-11-03", check_out="2026-11-05"
    ).to_document()

    assert document == {
        "check_in": "2026-11-03",
        "check_out": "2026-11-05",
        "total_nights": 2,
    }
    assert isinstance(document["check_in"], str)
    assert isinstance(document["check_out"], str)
    assert "T" not in document["check_in"]
    assert "T" not in document["check_out"]


def test_booking_json_dump_is_date_only():
    data = BookingCreate(
        check_in="2026-11-03", check_out="2026-11-05"
    ).model_dump(mode="json")

    assert data == {
        "check_in": "2026-11-03",
        "check_out": "2026-11-05",
        "total_nights": 2,
    }


def test_booking_rejects_timestamps_and_non_iso_strings():
    invalid_check_ins = [
        "2026-11-03T00:00:00Z",
        "2026-11-03T00:00:00+05:30",
        "2026-11-03 00:00:00",
        "20261103",
        "11/03/2026",
        datetime(2026, 11, 3),
        datetime(2026, 11, 3, tzinfo=timezone.utc),
        1700000000,
    ]

    for check_in in invalid_check_ins:
        with pytest.raises(ValidationError):
            BookingCreate(check_in=check_in, check_out="2026-11-05")


def test_booking_date_round_trip_does_not_shift_calendar_date():
    stored = BookingCreate(
        check_in="2026-11-03", check_out="2026-11-05"
    ).to_document()
    restored = BookingCreate(**stored)

    assert restored.check_in == date(2026, 11, 3)
    assert restored.check_out == date(2026, 11, 5)
    assert restored.total_nights == 2


def test_blocked_range_occupies_half_open_nights():
    blocked = BlockedDateCreate(
        start_date="2026-11-03", end_date="2026-11-05"
    )

    assert nights_between(blocked.start_date, blocked.end_date) == 2
    assert occupied_nights(blocked.start_date, blocked.end_date) == (
        date(2026, 11, 3),
        date(2026, 11, 4),
    )
    assert date(2026, 11, 5) not in occupied_nights(
        blocked.start_date, blocked.end_date
    )
    assert blocked.to_document() == {
        "start_date": "2026-11-03",
        "end_date": "2026-11-05",
    }


def test_blocked_range_rejects_empty_and_reversed_ranges():
    for start_date, end_date in [
        ("2026-11-03", "2026-11-03"),
        ("2026-11-05", "2026-11-03"),
    ]:
        with pytest.raises(ValidationError):
            BlockedDateCreate(start_date=start_date, end_date=end_date)


def test_blocked_range_rejects_timestamps():
    for start_date in [
        "2026-11-03T00:00:00Z",
        datetime(2026, 11, 3, tzinfo=timezone.utc),
        1700000000,
    ]:
        with pytest.raises(ValidationError):
            BlockedDateCreate(start_date=start_date, end_date="2026-11-05")
