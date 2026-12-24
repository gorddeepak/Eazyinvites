from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.auth import hash_password

ORIGIN = "http://localhost:5173"
PASSWORD = "BookingPassword123!"

PUBLIC_BOOKING_FIELDS = {
    "id",
    "listing_id",
    "listing_title",
    "listing_image_url",
    "check_in",
    "check_out",
    "total_nights",
    "guests",
    "price_per_night",
    "total_amount",
    "currency",
    "status",
    "payment_status",
    "created_at",
}


def unique(prefix):
    return f"{prefix}_{uuid4().hex[:10]}"


def create_user(database, username=None):
    username = username or unique("guest")
    salt, password_hash = hash_password(PASSWORD)
    result = database.users.insert_one(
        {
            "username": username,
            "email": f"{username}@example.com",
            "salt": salt,
            "hash": password_hash,
            "__v": 0,
        }
    )
    return {
        "_id": result.inserted_id,
        "id": str(result.inserted_id),
        "username": username,
        "email": f"{username}@example.com",
    }


def login(client, user):
    response = client.post(
        "/api/auth/login",
        json={"username": user["username"], "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response


def create_listing(
    database,
    owner_id=None,
    title="Booking Test Stay",
    price=4500,
    **overrides,
):
    document = {
        "title": title,
        "description": "A listing used by guest booking tests.",
        "image": {"url": "/images/booking-test.png", "filename": "booking"},
        "price": price,
        "location": "Varkala",
        "country": "India",
        "geometry": {"type": "Point", "coordinates": [76.7, 8.7]},
        "category": "Coastal Haven",
        "owner": owner_id,
        "max_guests": 6,
        "review": [],
        "__v": 0,
    }
    document.update(overrides)
    result = database.listings.insert_one(document)
    return str(result.inserted_id)


@pytest.fixture
def make_user(database):
    created = []

    def _make():
        user = create_user(database)
        created.append(user)
        return user

    yield _make

    if created:
        ids = [user["_id"] for user in created]
        database.bookings.delete_many({"guest_id": {"$in": ids}})
        database.users.delete_many({"_id": {"$in": ids}})


@pytest.fixture
def make_listing(database):
    created = []

    def _make(owner_id=None, **overrides):
        listing_id = create_listing(
            database, owner_id=owner_id, **overrides
        )
        created.append(ObjectId(listing_id))
        return listing_id

    yield _make

    if created:
        database.bookings.delete_many({"listing_id": {"$in": created}})
        database.blocked_dates.delete_many({"listing_id": {"$in": created}})
        database.availability_guards.delete_many({"listing_id": {"$in": created}})
        database.listings.delete_many({"_id": {"$in": created}})


def nights(check_in, check_out):
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def insert_booking(
    database,
    listing_id,
    check_in,
    check_out,
    guest_id=None,
    owner_id=None,
    status="confirmed",
    created_at=None,
):
    created_at = created_at or datetime.now(timezone.utc)
    result = database.bookings.insert_one(
        {
            "listing_id": ObjectId(listing_id),
            "owner_id": owner_id or ObjectId(),
            "guest_id": guest_id or ObjectId(),
            "guest": {
                "name": "Private Guest",
                "email": "private@example.com",
                "phone": "+91 90000 00000",
                "message": "private message",
            },
            "check_in": check_in,
            "check_out": check_out,
            "total_nights": nights(check_in, check_out),
            "guests": 2,
            "price_per_night": 2000,
            "total_amount": 2000 * nights(check_in, check_out),
            "currency": "INR",
            "status": status,
            "payment_status": "unpaid",
            "created_at": created_at,
            "updated_at": created_at,
            "responded_at": None,
            "cancelled_at": None,
        }
    )
    return result.inserted_id


def insert_block(database, listing_id, start_date, end_date):
    database.blocked_dates.insert_one(
        {
            "listing_id": ObjectId(listing_id),
            "owner_id": ObjectId(),
            "start_date": start_date,
            "end_date": end_date,
            "reason": "maintenance",
            "note": "private note",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )


def post_booking(client, listing_id, payload=None, headers=None):
    body = {
        "check_in": "2026-11-03",
        "check_out": "2026-11-05",
        "guests": 2,
        "guest_phone": "+91 98765 43210",
        "guest_message": "Arriving late.",
    }
    if payload:
        body.update(payload)
    return client.post(
        f"/api/listings/{listing_id}/bookings",
        json=body,
        headers={"Origin": ORIGIN} if headers is None else headers,
    )


# Booking creation


def test_authenticated_guest_creates_a_pending_unpaid_booking(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(
        owner_id=owner["_id"], title="Cliffside Cottage", price=4500
    )
    login(client, guest)

    response = post_booking(client, listing_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == PUBLIC_BOOKING_FIELDS
    assert body["status"] == "pending"
    assert body["payment_status"] == "unpaid"
    assert body["listing_id"] == listing_id
    assert body["listing_title"] == "Cliffside Cottage"
    assert body["check_in"] == "2026-11-03"
    assert body["check_out"] == "2026-11-05"
    assert body["total_nights"] == 2
    assert body["guests"] == 2
    assert body["price_per_night"] == 4500
    assert body["total_amount"] == 9000
    assert body["currency"] == "INR"

    stored = database.bookings.find_one({"_id": ObjectId(body["id"])})
    assert stored["guest_id"] == guest["_id"]
    assert stored["owner_id"] == owner["_id"]
    assert stored["status"] == "pending"
    assert stored["payment_status"] == "unpaid"
    assert stored["guest"] == {
        "name": guest["username"],
        "email": guest["email"],
        "phone": "+91 98765 43210",
        "message": "Arriving late.",
    }
    assert stored["check_in"] == "2026-11-03"
    assert stored["check_out"] == "2026-11-05"
    assert stored["total_nights"] == 2
    assert stored["price_per_night"] == 4500
    assert stored["total_amount"] == 9000
    assert stored["currency"] == "INR"
    assert stored["responded_at"] is None
    assert stored["cancelled_at"] is None
    assert isinstance(stored["created_at"], datetime)
    assert "T" not in stored["check_in"]
    assert "T" not in stored["check_out"]


def test_price_snapshot_survives_a_later_listing_price_change(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], price=4500)
    login(client, guest)
    assert post_booking(client, listing_id).status_code == 201

    database.listings.update_one(
        {"_id": ObjectId(listing_id)}, {"$set": {"price": 9999}}
    )
    response = client.get("/api/bookings/me")

    assert response.status_code == 200
    assert response.json()[0]["price_per_night"] == 4500
    assert response.json()[0]["total_amount"] == 9000


@pytest.mark.parametrize(
    "field, value",
    [
        ("guest_id", "64b0000000000000000000b1"),
        ("owner_id", "64b0000000000000000000a1"),
        ("status", "confirmed"),
        ("payment_status", "paid"),
        ("price_per_night", 1),
        ("total_amount", 1),
        ("currency", "USD"),
        ("total_nights", 99),
    ],
)
def test_client_cannot_supply_server_derived_fields(
    client, database, make_user, make_listing, field, value
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    login(client, guest)

    response = post_booking(client, listing_id, {field: value})

    assert response.status_code == 422
    assert database.bookings.count_documents({"guest_id": guest["_id"]}) == 0


# Availability


def test_confirmed_booking_conflict_prevents_creation(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    insert_booking(database, listing_id, "2026-11-03", "2026-11-05")
    login(client, guest)

    response = post_booking(
        client,
        listing_id,
        {"check_in": "2026-11-04", "check_out": "2026-11-07"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "message": "Those dates are not available",
        "conflicts": [
            {
                "start_date": "2026-11-03",
                "end_date": "2026-11-05",
                "status": "confirmed",
            }
        ],
    }
    assert database.bookings.count_documents({"guest_id": guest["_id"]}) == 0


def test_manual_block_conflict_prevents_creation(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    insert_block(database, listing_id, "2026-11-04", "2026-11-06")
    login(client, guest)

    response = post_booking(client, listing_id)

    assert response.status_code == 409
    assert response.json()["detail"]["conflicts"] == [
        {
            "start_date": "2026-11-04",
            "end_date": "2026-11-06",
            "status": "blocked",
        }
    ]
    assert database.bookings.count_documents({"guest_id": guest["_id"]}) == 0


def test_pending_requests_do_not_block_new_requests(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    insert_booking(
        database, listing_id, "2026-11-03", "2026-11-05", status="pending"
    )
    login(client, guest)

    response = post_booking(client, listing_id)

    assert response.status_code == 201, response.text


@pytest.mark.parametrize(
    "existing, requested",
    [
        # Existing checkout is the new check-in.
        (("2026-11-03", "2026-11-05"), ("2026-11-05", "2026-11-08")),
        # New checkout is the existing check-in.
        (("2026-11-05", "2026-11-08"), ("2026-11-03", "2026-11-05")),
    ],
)
def test_adjacent_reservations_are_accepted(
    client, database, make_user, make_listing, existing, requested
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    insert_booking(database, listing_id, *existing)
    login(client, guest)

    response = post_booking(
        client,
        listing_id,
        {"check_in": requested[0], "check_out": requested[1]},
    )

    assert response.status_code == 201, response.text


def test_two_overlapping_pending_requests_are_allowed(
    client, database, make_user, make_listing
):
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    first_guest = make_user()
    second_guest = make_user()

    login(client, first_guest)
    first = post_booking(client, listing_id)

    login(client, second_guest)
    second = post_booking(client, listing_id)

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    stored = list(
        database.bookings.find(
            {"listing_id": ObjectId(listing_id), "status": "pending"},
            {"guest_id": 1},
        )
    )
    assert len(stored) == 2
    assert {document["guest_id"] for document in stored} == {
        first_guest["_id"],
        second_guest["_id"],
    }


# Authentication and ownership


def test_create_booking_requires_authentication(client, make_listing):
    listing_id = make_listing()

    response = post_booking(client, listing_id)

    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required"}


@pytest.mark.parametrize("origin", [None, "https://evil.example"])
def test_create_booking_requires_a_trusted_origin(
    client, database, make_user, make_listing, origin
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    login(client, guest)
    headers = {"Origin": origin} if origin else {}

    response = post_booking(client, listing_id, headers=headers)

    assert response.status_code == 403
    assert database.bookings.count_documents({"guest_id": guest["_id"]}) == 0


def test_guest_cannot_retrieve_another_guests_booking(
    client, database, make_user, make_listing
):
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    guest = make_user()
    other_guest = make_user()
    other_booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        guest_id=other_guest["_id"],
    )
    login(client, guest)

    response = client.get(f"/api/bookings/{other_booking_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Booking not found"}


def test_guest_booking_history_only_returns_own_records(
    client, database, make_user, make_listing
):
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    guest = make_user()
    other_guest = make_user()

    older = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        guest_id=guest["_id"],
        created_at=datetime(2026, 10, 1, tzinfo=timezone.utc),
    )
    newer = insert_booking(
        database,
        listing_id,
        "2026-11-10",
        "2026-11-12",
        guest_id=guest["_id"],
        created_at=datetime(2026, 10, 2, tzinfo=timezone.utc),
    )
    insert_booking(
        database,
        listing_id,
        "2026-11-20",
        "2026-11-22",
        guest_id=other_guest["_id"],
    )
    login(client, guest)

    response = client.get("/api/bookings/me")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [
        str(newer),
        str(older),
    ]


def test_booking_history_does_not_expose_private_fields(
    client, database, make_user, make_listing
):
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], title="Private Stay")
    guest = make_user()
    insert_booking(
        database, listing_id, "2026-11-03", "2026-11-05", guest_id=guest["_id"]
    )
    login(client, guest)

    response = client.get("/api/bookings/me")

    assert response.status_code == 200
    item = response.json()[0]
    assert set(item) == PUBLIC_BOOKING_FIELDS
    assert item["listing_title"] == "Private Stay"
    assert "private@example.com" not in response.text
    assert "private message" not in response.text
    assert "guest_id" not in response.text
    assert "owner_id" not in response.text


def test_booking_history_serialises_created_at_as_utc(
    client, database, make_user, make_listing
):
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    guest = make_user()
    insert_booking(
        database, listing_id, "2026-11-03", "2026-11-05", guest_id=guest["_id"]
    )
    login(client, guest)

    response = client.get("/api/bookings/me")

    created_at = response.json()[0]["created_at"]
    assert datetime.fromisoformat(created_at).tzinfo is not None


# Individual booking


def test_guest_can_retrieve_own_booking(
    client, database, make_user, make_listing
):
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], title="My Stay")
    guest = make_user()
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-05", guest_id=guest["_id"]
    )
    login(client, guest)

    response = client.get(f"/api/bookings/{booking_id}")

    assert response.status_code == 200
    assert response.json()["id"] == str(booking_id)
    assert response.json()["listing_title"] == "My Stay"


@pytest.mark.parametrize("booking_id", ["not-an-object-id", str(ObjectId())])
def test_missing_or_malformed_booking_returns_404(
    client, make_user, booking_id
):
    guest = make_user()
    login(client, guest)

    response = client.get(f"/api/bookings/{booking_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Booking not found"}


def test_booking_history_requires_authentication(client):
    assert client.get("/api/bookings/me").status_code == 401
    assert client.get(f"/api/bookings/{ObjectId()}").status_code == 401


# API errors


def test_invalid_listing_id_returns_400(client, make_user):
    guest = make_user()
    login(client, guest)

    response = post_booking(client, "not-an-object-id")

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid listing id"}


def test_missing_listing_returns_404(client, make_user):
    guest = make_user()
    login(client, guest)

    response = post_booking(client, str(ObjectId()))

    assert response.status_code == 404
    assert response.json() == {"detail": "Listing not found"}


@pytest.mark.parametrize(
    "check_in, check_out",
    [
        ("2026-11-03T00:00:00Z", "2026-11-05"),
        ("11/03/2026", "2026-11-05"),
        ("2026-11-05", "2026-11-03"),
        ("2026-11-03", "2026-11-03"),
    ],
)
def test_invalid_dates_return_422(
    client, make_user, make_listing, check_in, check_out
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    login(client, guest)

    response = post_booking(
        client, listing_id, {"check_in": check_in, "check_out": check_out}
    )

    assert response.status_code == 422


def test_booking_at_or_below_capacity_succeeds(
    client, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], max_guests=4)
    login(client, guest)

    for count in (1, 4):
        response = post_booking(client, listing_id, {"guests": count})
        assert response.status_code == 201, response.text
        assert response.json()["guests"] == count


def test_booking_above_capacity_is_rejected(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], max_guests=4)
    login(client, guest)

    response = post_booking(client, listing_id, {"guests": 5})

    assert response.status_code == 422, response.text
    assert "maximum of 4 guests" in response.json()["detail"]
    assert (
        database.bookings.count_documents(
            {"listing_id": ObjectId(listing_id)}
        )
        == 0
    )


def test_listing_without_capacity_refuses_booking_requests(
    client, database, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], max_guests=None)
    login(client, guest)

    response = post_booking(client, listing_id, {"guests": 2})

    assert response.status_code == 422, response.text
    assert "Guest capacity has not been provided" in response.json()["detail"]
    assert (
        database.bookings.count_documents(
            {"listing_id": ObjectId(listing_id)}
        )
        == 0
    )


@pytest.mark.parametrize("max_guests", [None, 0, -1, "4", 4.5, True])
def test_malformed_capacity_refuses_booking_requests(
    client, make_user, make_listing, max_guests
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], max_guests=max_guests)
    login(client, guest)

    response = post_booking(client, listing_id, {"guests": 2})

    assert response.status_code == 422, response.text
    assert "Guest capacity has not been provided" in response.json()["detail"]


@pytest.mark.parametrize(
    "payload",
    [
        {"guests": 0},
        {"guests": -1},
        {"guests": "two"},
        {"guest_phone": ""},
        {"guest_phone": None},
    ],
)
def test_invalid_guest_details_return_422(
    client, make_user, make_listing, payload
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    login(client, guest)

    response = post_booking(client, listing_id, payload)

    assert response.status_code == 422


def test_missing_guest_phone_returns_422(
    client, make_user, make_listing
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    login(client, guest)

    response = client.post(
        f"/api/listings/{listing_id}/bookings",
        json={
            "check_in": "2026-11-03",
            "check_out": "2026-11-05",
            "guests": 2,
        },
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("price", [None, -1, 100.5, True])
def test_invalid_listing_price_returns_409(
    client, database, make_user, make_listing, price
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"], price=price)
    login(client, guest)

    response = post_booking(client, listing_id)

    assert response.status_code == 409
    assert response.json() == {"detail": "Listing price is not available"}
    assert database.bookings.count_documents({"guest_id": guest["_id"]}) == 0


def test_listing_without_owner_cannot_accept_bookings(
    client, database, make_user, make_listing
):
    guest = make_user()
    listing_id = make_listing(owner_id=None)
    login(client, guest)

    response = post_booking(client, listing_id)

    assert response.status_code == 409
    assert response.json() == {"detail": "Listing cannot accept bookings"}
    assert database.bookings.count_documents({"guest_id": guest["_id"]}) == 0


def test_database_failure_returns_503(
    client, make_user, make_listing, monkeypatch
):
    guest = make_user()
    owner = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    login(client, guest)

    def unavailable(*_args, **_kwargs):
        raise PyMongoError("no connection")

    monkeypatch.setattr("app.guest_bookings.check_availability", unavailable)

    response = post_booking(client, listing_id)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_owner_and_invalid_guest_requests(client, make_user, make_listing):
    host = make_user()
    lid = make_listing(owner_id=host["_id"])
    login(client, host)
    assert post_booking(client, lid).status_code == 409
    login(client, make_user())
    assert post_booking(client, lid, {"guest_phone": "x"}).status_code == 422
    assert post_booking(client, lid, {"check_in": "2026-09-30"}).status_code == 422
    assert post_booking(client, lid, {"check_out": "2030-09-30"}).status_code == 422


def test_retry_returns_the_same_request(client, database, make_user, make_listing):
    lid = make_listing(owner_id=make_user()["_id"])
    login(client, make_user())
    payload = {"request_id": uuid4().hex}
    first = post_booking(client, lid, payload)
    second = post_booking(client, lid, payload)
    assert first.json()["id"] == second.json()["id"]
    assert post_booking(client, lid, {**payload, "guests": 4}).status_code == 409
    assert database.bookings.count_documents(payload) == 1
