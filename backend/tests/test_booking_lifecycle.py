"""Host and guest booking lifecycle tests."""

from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from bson import ObjectId

from app.auth import hash_password
from app.availability_guards import (
    BLOCK,
    BOOKING,
    GUARDS_COLLECTION,
    MIGRATION_MARKER_ID,
    MIGRATION_MARKERS_COLLECTION,
    acquire_guard,
    guard_id,
)

ORIGIN = "http://localhost:5173"
PASSWORD = "LifecyclePassword123!"


def unique(prefix):
    return f"{prefix}_{uuid4().hex[:10]}"


def create_user(database, username=None):
    username = username or unique("user")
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
    client.cookies.clear()
    response = client.post(
        "/api/auth/login",
        json={"username": user["username"], "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response


def create_listing(database, owner_id=None, title="Lifecycle Test Stay"):
    result = database.listings.insert_one(
        {
            "title": title,
            "description": "A listing used by booking lifecycle tests.",
            "image": {"url": "/images/lifecycle-test.png", "filename": "life"},
            "price": 4500,
            "location": "Varkala",
            "country": "India",
            "geometry": {"type": "Point", "coordinates": [76.7, 8.7]},
            "category": "Coastal Haven",
            "owner": owner_id,
            "review": [],
            "__v": 0,
        }
    )
    return str(result.inserted_id)


def nights(check_in, check_out):
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def insert_booking(
    database,
    listing_id,
    check_in,
    check_out,
    status="pending",
    owner_id=None,
    guest_id=None,
    payment_status="paid",
    created_at=None,
):
    created_at = created_at or datetime.now(timezone.utc)
    result = database.bookings.insert_one(
        {
            "listing_id": ObjectId(listing_id),
            "owner_id": owner_id or ObjectId(),
            "guest_id": guest_id or ObjectId(),
            "guest": {
                "name": "Lifecycle Guest",
                "email": "lifecycle@example.com",
                "phone": "+91 90000 00000",
                "message": "Late arrival.",
            },
            "check_in": check_in,
            "check_out": check_out,
            "total_nights": nights(check_in, check_out),
            "guests": 2,
            "price_per_night": 2000,
            "total_amount": 2000 * nights(check_in, check_out),
            "currency": "INR",
            "status": status,
            "payment_status": payment_status,
            "created_at": created_at,
            "updated_at": created_at,
            "responded_at": None,
            "cancelled_at": None,
        }
    )
    return result.inserted_id


def insert_block(database, listing_id, start_date, end_date):
    result = database.blocked_dates.insert_one(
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
    return result.inserted_id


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
        listing_id = create_listing(database, owner_id=owner_id, **overrides)
        created.append(ObjectId(listing_id))
        return listing_id

    yield _make

    if created:
        database.bookings.delete_many({"listing_id": {"$in": created}})
        database.blocked_dates.delete_many({"listing_id": {"$in": created}})
        database.availability_guards.delete_many({"listing_id": {"$in": created}})
        database.listings.delete_many({"_id": {"$in": created}})


def accept_url(listing_id, booking_id):
    return f"/api/host/listings/{listing_id}/bookings/{booking_id}/accept"


def reject_url(listing_id, booking_id):
    return f"/api/host/listings/{listing_id}/bookings/{booking_id}/reject"


def host_cancel_url(listing_id, booking_id):
    return f"/api/host/listings/{listing_id}/bookings/{booking_id}/cancel"


def guest_cancel_url(booking_id):
    return f"/api/bookings/{booking_id}/cancel"


def blocks_url(listing_id):
    return f"/api/host/listings/{listing_id}/blocked-dates"


def availability_url(listing_id):
    return f"/api/listings/{listing_id}/availability"


def post(client, url, headers=None):
    return client.post(
        url, headers={"Origin": ORIGIN} if headers is None else headers
    )


def booking_status(database, booking_id):
    document = database.bookings.find_one({"_id": booking_id}, {"status": 1})
    return document["status"]


def stored_guard(database, resource_type, resource_id):
    return database[GUARDS_COLLECTION].find_one(
        {"_id": guard_id(resource_type, resource_id)}
    )


def unavailable_dates(client, listing_id):
    response = client.get(
        availability_url(listing_id),
        params={"start_date": "2026-11-01", "end_date": "2026-12-01"},
    )
    assert response.status_code == 200, response.text
    return [
        (item["start_date"], item["end_date"], item["status"])
        for item in response.json()["unavailable_ranges"]
    ]


# Host accept


def test_accept_confirms_pending_booking_and_acquires_guard(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        guest_id=guest["_id"],
    )
    login(client, host)

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(booking_id)
    assert body["status"] == "confirmed"
    assert body["payment_status"] == "paid"
    assert body["responded_at"] is not None

    stored = database.bookings.find_one({"_id": booking_id})
    assert stored["status"] == "confirmed"
    assert stored["payment_status"] == "paid"
    assert stored["responded_at"] is not None
    assert stored["updated_at"] is not None

    guard = stored_guard(database, BOOKING, booking_id)
    assert guard is not None
    assert guard["listing_id"] == ObjectId(listing_id)
    assert guard["occupied_dates"] == [
        "2026-11-03",
        "2026-11-04",
        "2026-11-05",
    ]

    assert unavailable_dates(client, listing_id) == [
        ("2026-11-03", "2026-11-06", "confirmed")
    ]


def test_accept_rejects_overlapping_pending_requests_only(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    target = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    overlapping = insert_booking(
        database, listing_id, "2026-11-05", "2026-11-08"
    )
    adjacent = insert_booking(database, listing_id, "2026-11-06", "2026-11-08")
    unrelated = insert_booking(database, listing_id, "2026-11-20", "2026-11-22")
    login(client, host)

    response = post(client, accept_url(listing_id, target))

    assert response.status_code == 200, response.text
    assert booking_status(database, target) == "confirmed"
    assert booking_status(database, overlapping) == "rejected"
    assert booking_status(database, adjacent) == "pending"
    assert booking_status(database, unrelated) == "pending"

    rejected = database.bookings.find_one({"_id": overlapping})
    assert rejected["responded_at"] is not None
    assert rejected["updated_at"] is not None
    assert stored_guard(database, BOOKING, overlapping) is None
    assert stored_guard(database, BOOKING, target) is not None


def test_accepting_a_confirmed_booking_is_an_idempotent_retry(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status="confirmed"
    )
    acquire_guard(
        database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
    )
    login(client, host)

    first = post(client, accept_url(listing_id, booking_id))
    second = post(client, accept_url(listing_id, booking_id))

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "confirmed"
    assert database[GUARDS_COLLECTION].count_documents(
        {"resource_type": BOOKING, "resource_id": booking_id}
    ) == 1


@pytest.mark.parametrize("status", ["rejected", "cancelled"])
def test_accept_rejects_terminal_bookings(
    client, database, make_user, make_listing, status
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status=status
    )
    login(client, host)

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 409
    assert booking_status(database, booking_id) == status
    assert stored_guard(database, BOOKING, booking_id) is None


def test_accept_conflicts_with_an_active_manual_block(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    block_id = insert_block(database, listing_id, "2026-11-04", "2026-11-07")
    acquire_guard(
        database, listing_id, BLOCK, block_id, "2026-11-04", "2026-11-07"
    )
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, host)

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 409
    assert response.json()["detail"]["message"] == "Those dates are not available"
    assert booking_status(database, booking_id) == "pending"
    assert stored_guard(database, BOOKING, booking_id) is None


def test_accept_conflicts_with_a_guard_without_its_source_record(
    client, database, make_user, make_listing
):
    """A guard acquired just before its source is written must fail closed."""
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    other_booking = ObjectId()
    acquire_guard(
        database,
        listing_id,
        BOOKING,
        other_booking,
        "2026-11-03",
        "2026-11-06",
    )
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, host)

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 409
    assert booking_status(database, booking_id) == "pending"
    assert stored_guard(database, BOOKING, booking_id) is None


def test_accept_requires_authentication(client, database, make_user, make_listing):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 401
    assert booking_status(database, booking_id) == "pending"


def test_accept_requires_a_trusted_origin(client, database, make_user, make_listing):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, host)

    response = client.post(accept_url(listing_id, booking_id))

    assert response.status_code == 403
    assert booking_status(database, booking_id) == "pending"


def test_accept_hides_another_hosts_booking(
    client, database, make_user, make_listing
):
    owner = make_user()
    other_host = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, other_host)

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 404
    assert booking_status(database, booking_id) == "pending"


def test_accept_scopes_the_booking_to_the_listing(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    other_listing = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, other_listing, "2026-11-03", "2026-11-06"
    )
    login(client, host)

    response = post(client, accept_url(listing_id, booking_id))

    assert response.status_code == 404
    assert booking_status(database, booking_id) == "pending"


def test_accept_rejects_an_invalid_booking_id(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = post(client, accept_url(listing_id, "not-an-object-id"))

    assert response.status_code == 404


# Host reject


def test_reject_pending_booking_releases_guard_and_preserves_payment(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    # A previous failed accept can leave a guard behind.
    acquire_guard(
        database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
    )
    login(client, host)

    response = post(client, reject_url(listing_id, booking_id))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "rejected"
    assert body["payment_status"] == "paid"
    assert body["responded_at"] is not None

    stored = database.bookings.find_one({"_id": booking_id})
    assert stored["status"] == "rejected"
    assert stored["payment_status"] == "paid"
    assert stored_guard(database, BOOKING, booking_id) is None


def test_reject_confirmed_booking_is_rejected(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status="confirmed"
    )
    login(client, host)

    response = post(client, reject_url(listing_id, booking_id))

    assert response.status_code == 409
    assert response.json()["detail"] == "Only pending bookings can be rejected"
    assert booking_status(database, booking_id) == "confirmed"


@pytest.mark.parametrize("status", ["rejected", "cancelled"])
def test_reject_terminal_booking_returns_409_and_finishes_cleanup(
    client, database, make_user, make_listing, status
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status=status
    )
    acquire_guard(
        database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
    )
    login(client, host)

    response = post(client, reject_url(listing_id, booking_id))

    assert response.status_code == 409
    assert booking_status(database, booking_id) == status
    assert stored_guard(database, BOOKING, booking_id) is None


def test_reject_requires_a_trusted_origin(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, host)

    response = client.post(reject_url(listing_id, booking_id))

    assert response.status_code == 403
    assert booking_status(database, booking_id) == "pending"


# Host cancel


def test_host_cancel_confirmed_booking_releases_guard(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status="confirmed"
    )
    acquire_guard(
        database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
    )
    login(client, host)

    response = post(client, host_cancel_url(listing_id, booking_id))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["payment_status"] == "paid"

    stored = database.bookings.find_one({"_id": booking_id})
    assert stored["status"] == "cancelled"
    assert stored["cancelled_at"] is not None
    assert stored["payment_status"] == "paid"
    assert stored_guard(database, BOOKING, booking_id) is None
    assert unavailable_dates(client, listing_id) == []


def test_host_cannot_cancel_a_pending_booking(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, host)

    response = post(client, host_cancel_url(listing_id, booking_id))

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Pending bookings must be rejected, not cancelled"
    )
    assert booking_status(database, booking_id) == "pending"


def test_host_cancel_is_idempotent_and_finishes_cleanup(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status="cancelled"
    )
    acquire_guard(
        database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
    )
    login(client, host)

    response = post(client, host_cancel_url(listing_id, booking_id))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert stored_guard(database, BOOKING, booking_id) is None


def test_host_cannot_cancel_a_rejected_booking(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06", status="rejected"
    )
    login(client, host)

    response = post(client, host_cancel_url(listing_id, booking_id))

    assert response.status_code == 409
    assert booking_status(database, booking_id) == "rejected"


# Guest cancel


@pytest.mark.parametrize("status", ["pending", "confirmed"])
def test_guest_cancel_releases_guard_and_preserves_payment(
    client, database, make_user, make_listing, status
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        status=status,
        guest_id=guest["_id"],
    )
    if status == "confirmed":
        acquire_guard(
            database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
        )
    login(client, guest)

    response = post(client, guest_cancel_url(booking_id))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["payment_status"] == "paid"

    stored = database.bookings.find_one({"_id": booking_id})
    assert stored["status"] == "cancelled"
    assert stored["cancelled_at"] is not None
    assert stored["payment_status"] == "paid"
    assert stored_guard(database, BOOKING, booking_id) is None
    assert unavailable_dates(client, listing_id) == []


def test_guest_cancel_is_idempotent_and_finishes_cleanup(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        status="cancelled",
        guest_id=guest["_id"],
    )
    acquire_guard(
        database, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-06"
    )
    login(client, guest)

    first = post(client, guest_cancel_url(booking_id))
    second = post(client, guest_cancel_url(booking_id))

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert stored_guard(database, BOOKING, booking_id) is None


def test_guest_cannot_cancel_a_rejected_booking(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        status="rejected",
        guest_id=guest["_id"],
    )
    login(client, guest)

    response = post(client, guest_cancel_url(booking_id))

    assert response.status_code == 409
    assert response.json()["detail"] == "Booking cannot be cancelled"
    assert booking_status(database, booking_id) == "rejected"


def test_guest_cannot_cancel_another_users_booking(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    other_guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        status="confirmed",
        guest_id=guest["_id"],
    )
    login(client, other_guest)

    response = post(client, guest_cancel_url(booking_id))

    assert response.status_code == 404
    assert booking_status(database, booking_id) == "confirmed"


def test_guest_cancel_requires_authentication(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        guest_id=guest["_id"],
    )

    response = post(client, guest_cancel_url(booking_id))

    assert response.status_code == 401
    assert booking_status(database, booking_id) == "pending"


def test_guest_cancel_requires_a_trusted_origin(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        guest_id=guest["_id"],
    )
    login(client, guest)

    response = client.post(guest_cancel_url(booking_id))

    assert response.status_code == 403
    assert booking_status(database, booking_id) == "pending"


# Migration readiness and manual blocks


def test_guarded_writes_fail_closed_when_migration_is_incomplete(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    login(client, host)
    database[MIGRATION_MARKERS_COLLECTION].delete_one(
        {"_id": MIGRATION_MARKER_ID}
    )

    accept = post(client, accept_url(listing_id, booking_id))
    block = client.post(
        blocks_url(listing_id),
        json={
            "start_date": "2026-11-10",
            "end_date": "2026-11-13",
            "reason": "maintenance",
            "note": "Bathroom renovation",
        },
        headers={"Origin": ORIGIN},
    )

    assert accept.status_code == 503
    assert accept.json()["detail"] == "Availability protection is not ready"
    assert block.status_code == 503
    assert booking_status(database, booking_id) == "pending"
    assert database.blocked_dates.count_documents(
        {"listing_id": ObjectId(listing_id)}
    ) == 0
    assert stored_guard(database, BOOKING, booking_id) is None

    # Reads keep working while the migration is incomplete.
    assert client.get(f"/api/host/listings/{listing_id}/bookings").status_code == 200
    assert client.get(
        availability_url(listing_id),
        params={"start_date": "2026-11-01", "end_date": "2026-12-01"},
    ).status_code == 200


def test_cleanup_and_rejection_work_when_migration_is_incomplete(
    client, database, make_user, make_listing
):
    host = make_user()
    guest = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    confirmed = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-06",
        status="confirmed",
        guest_id=guest["_id"],
    )
    acquire_guard(
        database, listing_id, BOOKING, confirmed, "2026-11-03", "2026-11-06"
    )
    pending = insert_booking(database, listing_id, "2026-11-10", "2026-11-12")
    acquire_guard(
        database, listing_id, BOOKING, pending, "2026-11-10", "2026-11-12"
    )
    database[MIGRATION_MARKERS_COLLECTION].delete_one(
        {"_id": MIGRATION_MARKER_ID}
    )

    login(client, guest)
    cancelled = post(client, guest_cancel_url(confirmed))
    assert cancelled.status_code == 200, cancelled.text
    assert booking_status(database, confirmed) == "cancelled"
    assert stored_guard(database, BOOKING, confirmed) is None

    login(client, host)
    rejected = post(client, reject_url(listing_id, pending))
    assert rejected.status_code == 200, rejected.text
    assert booking_status(database, pending) == "rejected"
    assert stored_guard(database, BOOKING, pending) is None


def test_block_create_acquires_and_delete_releases_the_guard(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.post(
        blocks_url(listing_id),
        json={
            "start_date": "2026-11-10",
            "end_date": "2026-11-13",
            "reason": "maintenance",
            "note": "Bathroom renovation",
        },
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text
    block_id = ObjectId(response.json()["id"])

    guard = stored_guard(database, BLOCK, block_id)
    assert guard is not None
    assert guard["occupied_dates"] == [
        "2026-11-10",
        "2026-11-11",
        "2026-11-12",
    ]

    deleted = client.delete(
        f"{blocks_url(listing_id)}/{block_id}", headers={"Origin": ORIGIN}
    )
    assert deleted.status_code == 200, deleted.text
    assert stored_guard(database, BLOCK, block_id) is None


def test_block_delete_retry_removes_a_leftover_guard(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    block_id = ObjectId()
    acquire_guard(
        database, listing_id, BLOCK, block_id, "2026-11-10", "2026-11-13"
    )
    login(client, host)

    response = client.delete(
        f"{blocks_url(listing_id)}/{block_id}", headers={"Origin": ORIGIN}
    )

    assert response.status_code == 200
    assert stored_guard(database, BLOCK, block_id) is None


def test_retry_cannot_reclaim_cancelled_dates(client, database, make_user, make_listing, monkeypatch):
    host = make_user()
    lid = make_listing(owner_id=host["_id"])
    bid = insert_booking(database, lid, "2026-11-03", "2026-11-06", status="confirmed")
    acquire_guard(database, lid, BOOKING, bid, "2026-11-03", "2026-11-06")
    login(client, host)

    def cancel_then_acquire(*args):
        database.bookings.update_one({"_id": bid}, {"$set": {"status": "cancelled"}})
        database.availability_guards.delete_one({"_id": guard_id(BOOKING, bid)})
        return acquire_guard(*args)

    monkeypatch.setattr("app.host.acquire_guard", cancel_then_acquire)
    assert post(client, accept_url(lid, bid)).status_code == 409
    assert stored_guard(database, BOOKING, bid) is None


def test_retirement_protects_active_stays_and_keeps_history(client, database, make_user, make_listing):
    host = make_user()
    lid = make_listing(owner_id=host["_id"])
    bid = insert_booking(database, lid, "2026-11-03", "2026-11-06")
    login(client, host)
    path = f"/api/listings/{lid}"
    assert client.delete(path, headers={"Origin": ORIGIN}).status_code == 409
    assert post(client, accept_url(lid, bid)).status_code == 200
    assert client.delete(path, headers={"Origin": ORIGIN}).status_code == 409
    assert client.get(path).status_code == 200
    assert post(client, host_cancel_url(lid, bid)).status_code == 200
    assert client.delete(path, headers={"Origin": ORIGIN}).json()["archived"]
    assert client.get(path).status_code == 404
    for endpoint in ("/api/listings", "/api/listings/search", "/api/listings/mine"):
        assert lid not in [row["id"] for row in client.get(endpoint).json()]
    assert client.get(f"/api/host/listings/{lid}/bookings").json()[0]["status"] == "cancelled"


def test_expired_and_over_capacity_requests(client, database, make_user, make_listing):
    host = make_user()
    lid = make_listing(owner_id=host["_id"])
    login(client, host)
    old = insert_booking(database, lid, "2026-09-01", "2026-09-03")
    past = insert_booking(database, lid, "2026-09-10", "2026-09-14", status="confirmed")
    assert post(client, accept_url(lid, old)).status_code == 409
    assert post(client, host_cancel_url(lid, past)).status_code == 409
    pending = insert_booking(database, lid, "2026-11-01", "2026-11-05")
    database.listings.update_one({"_id": ObjectId(lid)}, {"$set": {"max_guests": 1}})
    assert post(client, accept_url(lid, pending)).status_code == 409
    assert stored_guard(database, BOOKING, pending) is None
