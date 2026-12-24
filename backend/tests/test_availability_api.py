from datetime import date, datetime, timezone

import pytest
from bson import ObjectId

WINDOW = {"start_date": "2026-11-01", "end_date": "2026-12-01"}


@pytest.fixture
def listing_id(database, ids):
    value = ObjectId(ids["with_owner"])
    database.bookings.delete_many({"listing_id": value})
    database.blocked_dates.delete_many({"listing_id": value})
    yield value
    database.bookings.delete_many({"listing_id": value})
    database.blocked_dates.delete_many({"listing_id": value})


def _nights(check_in: str, check_out: str) -> int:
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def insert_booking(
    database,
    listing_id: ObjectId,
    check_in: str,
    check_out: str,
    status: str = "confirmed",
) -> None:
    database.bookings.insert_one(
        {
            "listing_id": listing_id,
            "owner_id": ObjectId(),
            "guest_id": ObjectId(),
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
    database, listing_id: ObjectId, start_date: str, end_date: str
) -> None:
    database.blocked_dates.insert_one(
        {
            "listing_id": listing_id,
            "owner_id": ObjectId(),
            "start_date": start_date,
            "end_date": end_date,
            "reason": "maintenance",
            "note": "private note",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )


def availability_url(listing_id: str) -> str:
    return f"/api/listings/{listing_id}/availability"


def test_availability_returns_confirmed_and_blocked_ranges(
    client, database, listing_id, ids
):
    insert_booking(database, listing_id, "2026-11-05", "2026-11-08")
    insert_block(database, listing_id, "2026-11-15", "2026-11-18")

    response = client.get(availability_url(ids["with_owner"]), params=WINDOW)

    assert response.status_code == 200
    assert response.json() == {
        "listing_id": ids["with_owner"],
        "start_date": "2026-11-01",
        "end_date": "2026-12-01",
        "unavailable_ranges": [
            {
                "start_date": "2026-11-05",
                "end_date": "2026-11-08",
                "status": "confirmed",
            },
            {
                "start_date": "2026-11-15",
                "end_date": "2026-11-18",
                "status": "blocked",
            },
        ],
    }


def test_availability_is_empty_without_conflicts(client, listing_id, ids):
    response = client.get(availability_url(ids["with_owner"]), params=WINDOW)

    assert response.status_code == 200
    assert response.json()["unavailable_ranges"] == []


def test_pending_bookings_are_not_returned(
    client, database, listing_id, ids
):
    insert_booking(
        database, listing_id, "2026-11-05", "2026-11-08", status="pending"
    )

    response = client.get(availability_url(ids["with_owner"]), params=WINDOW)

    assert response.status_code == 200
    assert response.json()["unavailable_ranges"] == []


def test_checkout_boundary_is_not_unavailable(
    client, database, listing_id, ids
):
    insert_booking(database, listing_id, "2026-11-03", "2026-11-05")

    response = client.get(
        availability_url(ids["with_owner"]),
        params={"start_date": "2026-11-05", "end_date": "2026-11-08"},
    )

    assert response.status_code == 200
    assert response.json()["unavailable_ranges"] == []


def test_overlapping_booking_is_returned(
    client, database, listing_id, ids
):
    insert_booking(database, listing_id, "2026-11-03", "2026-11-05")

    response = client.get(
        availability_url(ids["with_owner"]),
        params={"start_date": "2026-11-04", "end_date": "2026-11-07"},
    )

    assert response.status_code == 200
    assert response.json()["unavailable_ranges"] == [
        {
            "start_date": "2026-11-03",
            "end_date": "2026-11-05",
            "status": "confirmed",
        }
    ]


def test_missing_listing_returns_404(client, ids):
    response = client.get(availability_url(ids["missing"]), params=WINDOW)

    assert response.status_code == 404
    assert response.json() == {"detail": "Listing not found"}


def test_invalid_listing_id_returns_400(client):
    response = client.get(availability_url("not-an-object-id"), params=WINDOW)

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid listing id"}


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-11-01T00:00:00Z", "end_date": "2026-12-01"},
        {"start_date": "11/01/2026", "end_date": "2026-12-01"},
        {"start_date": "20261101", "end_date": "2026-12-01"},
    ],
)
def test_invalid_date_format_returns_422(client, ids, params):
    response = client.get(availability_url(ids["with_owner"]), params=params)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-12-01", "end_date": "2026-11-01"},
        {"start_date": "2026-11-01", "end_date": "2026-11-01"},
    ],
)
def test_invalid_date_range_returns_422(client, ids, params):
    response = client.get(availability_url(ids["with_owner"]), params=params)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"start_date": "2026-11-01"},
        {"end_date": "2026-12-01"},
    ],
)
def test_missing_query_parameters_return_422(client, ids, params):
    response = client.get(availability_url(ids["with_owner"]), params=params)

    assert response.status_code == 422


def test_public_response_does_not_expose_private_booking_data(
    client, database, listing_id, ids
):
    insert_booking(database, listing_id, "2026-11-05", "2026-11-08")

    response = client.get(availability_url(ids["with_owner"]), params=WINDOW)

    assert response.status_code == 200
    body = response.json()
    assert set(body["unavailable_ranges"][0]) == {
        "start_date",
        "end_date",
        "status",
    }

    for secret in [
        "Private Guest",
        "private@example.com",
        "+91 90000 00000",
        "private message",
        "private note",
        "guest_id",
        "owner_id",
        "payment_status",
        "price_per_night",
    ]:
        assert secret not in response.text
