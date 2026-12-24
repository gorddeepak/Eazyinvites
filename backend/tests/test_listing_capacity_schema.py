"""Direct schema tests for listing capacity and booking guest counts."""

import pytest
from pydantic import ValidationError

from app.schemas import BookingCreateRequest, ListingCreate, ListingUpdate

LISTING = {
    "title": "Test Cabin",
    "description": "A quiet test cabin.",
    "price": 2500,
    "location": "Manali",
    "country": "India",
    "category": "Mountain Escape",
    "image": {"url": "/images/manali.png", "filename": "listingimage"},
}

BOOKING = {
    "check_in": "2026-11-03",
    "check_out": "2026-11-05",
    "guest_phone": "+91 98765 43210",
}


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_guests", 1),
        ("max_guests", 6),
        ("bedrooms", 0),
        ("bedrooms", 3),
        ("beds", 1),
        ("beds", 4),
        ("bathrooms", 1),
        ("bathrooms", 1.5),
        ("bathrooms", 2.5),
    ],
)
def test_valid_capacity_values_are_accepted(field, value):
    listing = ListingCreate(**LISTING, **{field: value})

    assert getattr(listing, field) == value


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_guests": 0},
        {"max_guests": -1},
        {"max_guests": True},
        {"max_guests": "6"},
        {"max_guests": 1.5},
        {"bedrooms": -1},
        {"bedrooms": True},
        {"bedrooms": "3"},
        {"bedrooms": 1.5},
        {"beds": 0},
        {"beds": True},
        {"beds": "4"},
        {"beds": 1.5},
        {"bathrooms": 0},
        {"bathrooms": -1},
        {"bathrooms": True},
        {"bathrooms": "2.5"},
    ],
)
def test_invalid_capacity_values_are_rejected(overrides):
    with pytest.raises(ValidationError):
        ListingCreate(**LISTING, **overrides)


def test_listing_update_preserves_omitted_capacity_fields():
    update = ListingUpdate(max_guests=8)

    assert update.model_dump(exclude_unset=True, exclude_none=True) == {
        "max_guests": 8
    }


@pytest.mark.parametrize("guests", [1, 4])
def test_valid_booking_guest_counts_are_accepted(guests):
    booking = BookingCreateRequest(**BOOKING, guests=guests)

    assert booking.guests == guests


@pytest.mark.parametrize("guests", [0, -1, True, "2", 1.5])
def test_invalid_booking_guest_counts_are_rejected(guests):
    with pytest.raises(ValidationError):
        BookingCreateRequest(**BOOKING, guests=guests)
