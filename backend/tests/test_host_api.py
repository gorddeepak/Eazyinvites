"""Host dashboard API tests."""

from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.auth import hash_password

ORIGIN = "http://localhost:5173"
PASSWORD = "HostPassword123!"

HOST_LISTING_FIELDS = {
    "id",
    "title",
    "image_url",
    "archived",
    "location",
    "country",
    "price",
}

HOST_BOOKING_FIELDS = {
    "id",
    "listing_id",
    "check_in",
    "check_out",
    "total_nights",
    "guests",
    "guest_name",
    "guest_email",
    "guest_phone",
    "guest_message",
    "price_per_night",
    "total_amount",
    "currency",
    "status",
    "payment_status",
    "created_at",
    "responded_at",
}

HOST_BLOCK_FIELDS = {
    "id",
    "start_date",
    "end_date",
    "reason",
    "note",
    "created_at",
}


def unique(prefix):
    return f"{prefix}_{uuid4().hex[:10]}"


def create_user(database, username=None):
    username = username or unique("host")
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
    title="Host Test Stay",
    price=4500,
    image=True,
):
    document = {
        "title": title,
        "description": "A listing used by host dashboard tests.",
        "price": price,
        "location": "Varkala",
        "country": "India",
        "geometry": {"type": "Point", "coordinates": [76.7, 8.7]},
        "category": "Coastal Haven",
        "owner": owner_id,
        "review": [],
        "__v": 0,
    }
    if image:
        document["image"] = {
            "url": "/images/host-test.png",
            "filename": "host-test",
        }
    result = database.listings.insert_one(document)
    return str(result.inserted_id)


def nights(check_in, check_out):
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def insert_booking(
    database,
    listing_id,
    check_in,
    check_out,
    status="confirmed",
    owner_id=None,
    guest_id=None,
    price_per_night=2000,
    created_at=None,
):
    created_at = created_at or datetime.now(timezone.utc)
    result = database.bookings.insert_one(
        {
            "listing_id": ObjectId(listing_id),
            "owner_id": owner_id or ObjectId(),
            "guest_id": guest_id or ObjectId(),
            "guest": {
                "name": "Guest Name",
                "email": "guest@example.com",
                "phone": "+91 90000 00000",
                "message": "Please keep the gate open.",
            },
            "check_in": check_in,
            "check_out": check_out,
            "total_nights": nights(check_in, check_out),
            "guests": 2,
            "price_per_night": price_per_night,
            "total_amount": price_per_night * nights(check_in, check_out),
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


def insert_block(
    database,
    listing_id,
    start_date,
    end_date,
    owner_id=None,
    reason="maintenance",
    note="private note",
):
    result = database.blocked_dates.insert_one(
        {
            "listing_id": ObjectId(listing_id),
            "owner_id": owner_id or ObjectId(),
            "start_date": start_date,
            "end_date": end_date,
            "reason": reason,
            "note": note,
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


def bookings_url(listing_id):
    return f"/api/host/listings/{listing_id}/bookings"


def blocks_url(listing_id):
    return f"/api/host/listings/{listing_id}/blocked-dates"


def block_url(listing_id, block_id):
    return f"/api/host/listings/{listing_id}/blocked-dates/{block_id}"


def block_body(start_date="2026-11-10", end_date="2026-11-13", **overrides):
    body = {
        "start_date": start_date,
        "end_date": end_date,
        "reason": "maintenance",
        "note": "Bathroom renovation",
    }
    body.update(overrides)
    return body


def post_block(client, listing_id, body=None, headers=None):
    return client.post(
        blocks_url(listing_id),
        json=body if body is not None else block_body(),
        headers={"Origin": ORIGIN} if headers is None else headers,
    )


# Authorization


def test_host_endpoints_require_authentication(client, make_listing):
    listing_id = make_listing()

    assert client.get("/api/host/listings").status_code == 401
    assert client.get(bookings_url(listing_id)).status_code == 401
    assert client.get(blocks_url(listing_id)).status_code == 401
    assert client.post(blocks_url(listing_id), json=block_body()).status_code == 401
    assert client.delete(block_url(listing_id, ObjectId())).status_code == 401


def test_host_can_access_own_listing_bookings_and_blocks(
    client, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    assert client.get(bookings_url(listing_id)).status_code == 200
    assert client.get(blocks_url(listing_id)).status_code == 200
    assert post_block(client, listing_id).status_code == 201


@pytest.mark.parametrize(
    "method, path_for",
    [
        ("get", lambda listing_id: bookings_url(listing_id)),
        ("get", lambda listing_id: blocks_url(listing_id)),
        ("post", lambda listing_id: blocks_url(listing_id)),
    ],
)
def test_host_cannot_access_another_hosts_listing(
    client, database, make_user, make_listing, method, path_for
):
    owner = make_user()
    other_host = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    insert_booking(database, listing_id, "2026-11-03", "2026-11-05")
    insert_block(database, listing_id, "2026-11-10", "2026-11-12")
    login(client, other_host)

    if method == "get":
        response = client.get(path_for(listing_id))
    else:
        response = post_block(client, listing_id)

    assert response.status_code == 404
    assert response.json() == {"detail": "Listing not found"}
    assert "guest@example.com" not in response.text
    assert database.blocked_dates.count_documents(
        {"listing_id": ObjectId(listing_id)}
    ) == 1


def test_host_cannot_delete_another_hosts_block(
    client, database, make_user, make_listing
):
    owner = make_user()
    other_host = make_user()
    listing_id = make_listing(owner_id=owner["_id"])
    block_id = insert_block(database, listing_id, "2026-11-10", "2026-11-12")
    login(client, other_host)

    response = client.delete(
        block_url(listing_id, block_id), headers={"Origin": ORIGIN}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Listing not found"}
    assert database.blocked_dates.count_documents({"_id": block_id}) == 1


@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/api/host/listings/not-an-object-id/bookings"),
        ("get", "/api/host/listings/not-an-object-id/blocked-dates"),
        ("post", "/api/host/listings/not-an-object-id/blocked-dates"),
    ],
)
def test_invalid_listing_id_returns_400(
    client, make_user, method, path
):
    host = make_user()
    login(client, host)

    if method == "get":
        response = client.get(path)
    else:
        response = client.post(
            path, json=block_body(), headers={"Origin": ORIGIN}
        )

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid listing id"}


def test_missing_listing_returns_404(client, make_user):
    host = make_user()
    login(client, host)
    missing = str(ObjectId())

    assert client.get(bookings_url(missing)).status_code == 404
    assert client.get(blocks_url(missing)).status_code == 404
    assert post_block(client, missing).status_code == 404
    assert (
        client.delete(
            block_url(missing, ObjectId()), headers={"Origin": ORIGIN}
        ).status_code
        == 404
    )


def test_block_creation_requires_a_trusted_origin(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = post_block(client, listing_id, headers={})

    assert response.status_code == 403
    assert database.blocked_dates.count_documents(
        {"listing_id": ObjectId(listing_id)}
    ) == 0


def test_block_deletion_requires_a_trusted_origin(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    block_id = insert_block(database, listing_id, "2026-11-10", "2026-11-12")
    login(client, host)

    response = client.delete(block_url(listing_id, block_id), headers={})

    assert response.status_code == 403
    assert database.blocked_dates.count_documents({"_id": block_id}) == 1


# Host listings


def test_empty_host_listing_list_returns_empty_array(
    client, make_user
):
    host = make_user()
    login(client, host)

    response = client.get("/api/host/listings")

    assert response.status_code == 200
    assert response.json() == []


def test_host_listings_only_returns_own_properties(
    client, make_user, make_listing
):
    host = make_user()
    other_host = make_user()
    own_first = make_listing(owner_id=host["_id"], title="Alpha Stay")
    own_second = make_listing(owner_id=host["_id"], title="Zulu Stay")
    make_listing(owner_id=other_host["_id"], title="Someone Else Stay")
    make_listing(owner_id=None, title="Unclaimed Stay")
    login(client, host)

    response = client.get("/api/host/listings")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [
        own_first,
        own_second,
    ]


def test_host_listing_summary_fields(client, make_user, make_listing):
    host = make_user()
    listing_id = make_listing(
        owner_id=host["_id"], title="Cliffside Cottage", price=4500
    )
    login(client, host)

    response = client.get("/api/host/listings")

    assert response.status_code == 200
    item = response.json()[0]
    assert set(item) == HOST_LISTING_FIELDS
    assert item == {
        "id": listing_id,
        "title": "Cliffside Cottage",
        "image_url": "/images/host-test.png",
        "archived": False,
        "location": "Varkala",
        "country": "India",
        "price": 4500,
    }
    # The summary must stay lightweight.
    assert "description" not in response.text
    assert "owner" not in response.text


def test_host_listing_summary_tolerates_missing_image(
    client, make_user, make_listing
):
    host = make_user()
    make_listing(owner_id=host["_id"], image=False)
    login(client, host)

    response = client.get("/api/host/listings")

    assert response.status_code == 200
    assert response.json()[0]["image_url"] is None


# Host bookings


def test_host_sees_all_booking_statuses_newest_first(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    pending = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        status="pending",
        owner_id=host["_id"],
        created_at=datetime(2026, 10, 1, tzinfo=timezone.utc),
    )
    confirmed = insert_booking(
        database,
        listing_id,
        "2026-11-10",
        "2026-11-12",
        status="confirmed",
        owner_id=host["_id"],
        created_at=datetime(2026, 10, 2, tzinfo=timezone.utc),
    )
    rejected = insert_booking(
        database,
        listing_id,
        "2026-11-20",
        "2026-11-22",
        status="rejected",
        owner_id=host["_id"],
        created_at=datetime(2026, 10, 3, tzinfo=timezone.utc),
    )
    cancelled = insert_booking(
        database,
        listing_id,
        "2026-11-25",
        "2026-11-27",
        status="cancelled",
        owner_id=host["_id"],
        created_at=datetime(2026, 10, 4, tzinfo=timezone.utc),
    )
    login(client, host)

    response = client.get(bookings_url(listing_id))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [
        str(cancelled),
        str(rejected),
        str(confirmed),
        str(pending),
    ]
    assert {item["status"] for item in body} == {
        "pending",
        "confirmed",
        "rejected",
        "cancelled",
    }


def test_host_booking_fields_and_guest_contact(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"], price=4500)
    insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        owner_id=host["_id"],
        price_per_night=2000,
    )
    login(client, host)

    response = client.get(bookings_url(listing_id))

    assert response.status_code == 200
    item = response.json()[0]
    assert set(item) == HOST_BOOKING_FIELDS
    assert item["listing_id"] == listing_id
    assert item["check_in"] == "2026-11-03"
    assert item["check_out"] == "2026-11-05"
    assert item["total_nights"] == 2
    assert item["guests"] == 2
    assert item["guest_name"] == "Guest Name"
    assert item["guest_email"] == "guest@example.com"
    assert item["guest_phone"] == "+91 90000 00000"
    assert item["guest_message"] == "Please keep the gate open."
    assert item["status"] == "confirmed"
    assert item["payment_status"] == "unpaid"
    assert item["responded_at"] is None
    assert datetime.fromisoformat(item["created_at"]).tzinfo is not None


def test_host_booking_uses_price_snapshot_not_current_listing_price(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"], price=4500)
    insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        owner_id=host["_id"],
        price_per_night=2000,
    )
    database.listings.update_one(
        {"_id": ObjectId(listing_id)}, {"$set": {"price": 9999}}
    )
    login(client, host)

    response = client.get(bookings_url(listing_id))

    assert response.status_code == 200
    item = response.json()[0]
    assert item["price_per_night"] == 2000
    assert item["total_amount"] == 4000


def test_booking_list_does_not_leak_other_listings(
    client, database, make_user, make_listing
):
    host = make_user()
    other_host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    other_listing = make_listing(owner_id=other_host["_id"])
    insert_booking(database, listing_id, "2026-11-03", "2026-11-05")
    insert_booking(
        database,
        other_listing,
        "2026-11-10",
        "2026-11-12",
        guest_id=ObjectId(),
    )
    login(client, host)

    response = client.get(bookings_url(listing_id))

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["listing_id"] == listing_id


@pytest.mark.parametrize(
    "status", ["pending", "confirmed", "rejected", "cancelled"]
)
def test_booking_status_filter(
    client, database, make_user, make_listing, status
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    for existing in ("pending", "confirmed", "rejected", "cancelled"):
        insert_booking(
            database,
            listing_id,
            "2026-11-03",
            "2026-11-05",
            status=existing,
            owner_id=host["_id"],
        )
    login(client, host)

    response = client.get(bookings_url(listing_id), params={"status": status})

    assert response.status_code == 200
    assert [item["status"] for item in response.json()] == [status]


def test_invalid_status_filter_returns_422(
    client, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.get(
        bookings_url(listing_id), params={"status": "unknown"}
    )

    assert response.status_code == 422


def test_booking_date_window_uses_half_open_overlap(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    overlapping_start = insert_booking(
        database,
        listing_id,
        "2026-11-01",
        "2026-11-05",
        owner_id=host["_id"],
    )
    inside = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-04",
        owner_id=host["_id"],
    )
    overlapping_end = insert_booking(
        database,
        listing_id,
        "2026-11-06",
        "2026-11-09",
        owner_id=host["_id"],
    )
    # Adjacent ranges must not match a half-open window.
    insert_booking(
        database,
        listing_id,
        "2026-11-01",
        "2026-11-03",
        owner_id=host["_id"],
    )
    insert_booking(
        database,
        listing_id,
        "2026-11-07",
        "2026-11-09",
        owner_id=host["_id"],
    )
    login(client, host)

    response = client.get(
        bookings_url(listing_id),
        params={"start_date": "2026-11-03", "end_date": "2026-11-07"},
    )

    assert response.status_code == 200
    assert {item["id"] for item in response.json()} == {
        str(overlapping_start),
        str(inside),
        str(overlapping_end),
    }


def test_booking_window_excludes_adjacent_stay(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_booking(
        database,
        listing_id,
        "2026-11-01",
        "2026-11-03",
        owner_id=host["_id"],
    )
    login(client, host)

    response = client.get(
        bookings_url(listing_id),
        params={"start_date": "2026-11-03", "end_date": "2026-11-07"},
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-11-03"},
        {"end_date": "2026-11-07"},
    ],
)
def test_incomplete_date_window_returns_422(
    client, make_user, make_listing, params
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.get(bookings_url(listing_id), params=params)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-11-07", "end_date": "2026-11-03"},
        {"start_date": "2026-11-03", "end_date": "2026-11-03"},
    ],
)
def test_reversed_or_empty_window_returns_422(
    client, make_user, make_listing, params
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.get(bookings_url(listing_id), params=params)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-11-03T00:00:00Z", "end_date": "2026-11-07"},
        {"start_date": "11/03/2026", "end_date": "2026-11-07"},
        {"start_date": "20261103", "end_date": "2026-11-07"},
    ],
)
def test_invalid_window_date_format_returns_422(
    client, make_user, make_listing, params
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.get(bookings_url(listing_id), params=params)

    assert response.status_code == 422


def test_booking_limit_bounds_the_result(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    for day in range(1, 5):
        insert_booking(
            database,
            listing_id,
            f"2026-11-0{day}",
            f"2026-11-0{day + 1}",
            owner_id=host["_id"],
            created_at=datetime(2026, 10, day, tzinfo=timezone.utc),
        )
    login(client, host)

    response = client.get(bookings_url(listing_id), params={"limit": 2})

    assert response.status_code == 200
    assert len(response.json()) == 2
    second = client.get(bookings_url(listing_id), params={"limit": 2, "before": response.json()[-1]["id"]})
    assert second.status_code == 200
    assert len({b["id"] for b in response.json() + second.json()}) == 4


@pytest.mark.parametrize("limit", [0, -1, 501])
def test_invalid_booking_limit_returns_422(
    client, make_user, make_listing, limit
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.get(bookings_url(listing_id), params={"limit": limit})

    assert response.status_code == 422


# Blocked dates


def test_host_lists_own_blocks_in_calendar_order(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    later = insert_block(database, listing_id, "2026-11-20", "2026-11-22")
    earlier = insert_block(database, listing_id, "2026-11-05", "2026-11-07")
    login(client, host)

    response = client.get(blocks_url(listing_id))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [str(earlier), str(later)]
    assert set(body[0]) == HOST_BLOCK_FIELDS
    assert body[0]["reason"] == "maintenance"
    assert body[0]["note"] == "private note"
    assert datetime.fromisoformat(body[0]["created_at"]).tzinfo is not None


def test_block_list_date_window_uses_half_open_overlap(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    overlapping = insert_block(database, listing_id, "2026-11-02", "2026-11-04")
    insert_block(database, listing_id, "2026-11-01", "2026-11-03")
    insert_block(database, listing_id, "2026-11-07", "2026-11-09")
    login(client, host)

    response = client.get(
        blocks_url(listing_id),
        params={"start_date": "2026-11-03", "end_date": "2026-11-07"},
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [str(overlapping)]


def test_block_list_only_returns_requested_listing(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    other_listing = make_listing(owner_id=host["_id"])
    own = insert_block(database, listing_id, "2026-11-05", "2026-11-07")
    insert_block(database, other_listing, "2026-11-05", "2026-11-07")
    login(client, host)

    response = client.get(blocks_url(listing_id))

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [str(own)]


def test_create_block_derives_owner_and_listing_from_session(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = post_block(client, listing_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == HOST_BLOCK_FIELDS
    assert body["start_date"] == "2026-11-10"
    assert body["end_date"] == "2026-11-13"
    assert body["reason"] == "maintenance"
    assert body["note"] == "Bathroom renovation"

    stored = database.blocked_dates.find_one({"_id": ObjectId(body["id"])})
    assert stored["listing_id"] == ObjectId(listing_id)
    assert stored["owner_id"] == host["_id"]
    assert stored["start_date"] == "2026-11-10"
    assert stored["end_date"] == "2026-11-13"
    assert isinstance(stored["created_at"], datetime)


def test_block_cannot_overlap_a_confirmed_booking(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        owner_id=host["_id"],
    )
    login(client, host)

    response = post_block(
        client, listing_id, block_body("2026-11-04", "2026-11-07")
    )

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "message": "Those dates cannot be blocked",
        "conflicts": [
            {
                "start_date": "2026-11-03",
                "end_date": "2026-11-05",
                "status": "confirmed",
            }
        ],
    }
    assert database.blocked_dates.count_documents(
        {"listing_id": ObjectId(listing_id)}
    ) == 0


def test_block_may_start_when_a_confirmed_booking_ends(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        owner_id=host["_id"],
    )
    login(client, host)

    response = post_block(
        client, listing_id, block_body("2026-11-05", "2026-11-08")
    )

    assert response.status_code == 201, response.text


def test_block_may_end_when_a_confirmed_booking_starts(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_booking(
        database,
        listing_id,
        "2026-11-05",
        "2026-11-08",
        owner_id=host["_id"],
    )
    login(client, host)

    response = post_block(
        client, listing_id, block_body("2026-11-02", "2026-11-05")
    )

    assert response.status_code == 201, response.text


@pytest.mark.parametrize("status", ["pending", "rejected", "cancelled"])
def test_non_confirmed_bookings_do_not_prevent_a_block(
    client, database, make_user, make_listing, status
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_booking(
        database,
        listing_id,
        "2026-11-10",
        "2026-11-13",
        status=status,
        owner_id=host["_id"],
    )
    login(client, host)

    response = post_block(client, listing_id)

    assert response.status_code == 201, response.text


def test_block_cannot_overlap_an_existing_manual_block(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_block(database, listing_id, "2026-11-09", "2026-11-12")
    login(client, host)

    response = post_block(client, listing_id)

    assert response.status_code == 409
    assert response.json()["detail"]["conflicts"] == [
        {
            "start_date": "2026-11-09",
            "end_date": "2026-11-12",
            "status": "blocked",
        }
    ]
    assert database.blocked_dates.count_documents(
        {"listing_id": ObjectId(listing_id)}
    ) == 1


def test_adjacent_manual_blocks_are_allowed(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_block(database, listing_id, "2026-11-09", "2026-11-10")
    login(client, host)

    response = post_block(
        client, listing_id, block_body("2026-11-10", "2026-11-13")
    )

    assert response.status_code == 201, response.text


@pytest.mark.parametrize(
    "body",
    [
        block_body(start_date="2026-11-13", end_date="2026-11-10"),
        block_body(start_date="2026-11-10", end_date="2026-11-10"),
        block_body(start_date="11/10/2026"),
        block_body(start_date="2026-11-10T00:00:00Z"),
        block_body(reason="holiday"),
        {"start_date": "2026-11-10", "end_date": "2026-11-13"},
        block_body(listing_id=str(ObjectId())),
        block_body(owner_id=str(ObjectId())),
        block_body(note="x" * 1001),
    ],
)
def test_invalid_block_payload_returns_422(
    client, database, make_user, make_listing, body
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = post_block(client, listing_id, body)

    assert response.status_code == 422
    assert database.blocked_dates.count_documents(
        {"listing_id": ObjectId(listing_id)}
    ) == 0


def test_delete_block_removes_only_that_block(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    removed = insert_block(database, listing_id, "2026-11-05", "2026-11-07")
    kept = insert_block(database, listing_id, "2026-11-10", "2026-11-12")
    login(client, host)

    response = client.delete(
        block_url(listing_id, removed), headers={"Origin": ORIGIN}
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert database.blocked_dates.count_documents({"_id": removed}) == 0
    assert database.blocked_dates.count_documents({"_id": kept}) == 1


@pytest.mark.parametrize("block_id", ["not-an-object-id", str(ObjectId())])
def test_missing_or_malformed_block_returns_404(
    client, make_user, make_listing, block_id
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    response = client.delete(
        block_url(listing_id, block_id), headers={"Origin": ORIGIN}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Blocked date not found"}


def test_block_cannot_be_deleted_through_another_listing(
    client, database, make_user, make_listing
):
    host = make_user()
    first_listing = make_listing(owner_id=host["_id"])
    second_listing = make_listing(owner_id=host["_id"])
    block_id = insert_block(
        database, second_listing, "2026-11-05", "2026-11-07"
    )
    login(client, host)

    response = client.delete(
        block_url(first_listing, block_id), headers={"Origin": ORIGIN}
    )

    assert response.status_code == 404
    assert database.blocked_dates.count_documents({"_id": block_id}) == 1


# Availability integration


def test_created_block_appears_in_public_availability(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    created = post_block(
        client, listing_id, block_body("2026-11-10", "2026-11-13")
    )
    assert created.status_code == 201, created.text

    response = client.get(
        f"/api/listings/{listing_id}/availability",
        params={"start_date": "2026-11-01", "end_date": "2026-12-01"},
    )

    assert response.status_code == 200
    assert response.json()["unavailable_ranges"] == [
        {
            "start_date": "2026-11-10",
            "end_date": "2026-11-13",
            "status": "blocked",
        }
    ]


def test_deleting_a_block_restores_public_availability(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    block_id = insert_block(database, listing_id, "2026-11-10", "2026-11-13")
    login(client, host)
    params = {"start_date": "2026-11-01", "end_date": "2026-12-01"}

    before = client.get(
        f"/api/listings/{listing_id}/availability", params=params
    )
    assert before.status_code == 200
    assert len(before.json()["unavailable_ranges"]) == 1

    deleted = client.delete(
        block_url(listing_id, block_id), headers={"Origin": ORIGIN}
    )
    assert deleted.status_code == 200

    after = client.get(
        f"/api/listings/{listing_id}/availability", params=params
    )
    assert after.status_code == 200
    assert after.json()["unavailable_ranges"] == []


def test_deleting_a_block_does_not_touch_confirmed_bookings(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    booking_id = insert_booking(
        database,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        owner_id=host["_id"],
    )
    block_id = insert_block(database, listing_id, "2026-11-10", "2026-11-13")
    login(client, host)

    assert (
        client.delete(
            block_url(listing_id, block_id), headers={"Origin": ORIGIN}
        ).status_code
        == 200
    )

    stored = database.bookings.find_one({"_id": booking_id})
    assert stored is not None
    assert stored["status"] == "confirmed"


def test_pending_booking_is_returned_but_does_not_block_dates(
    client, database, make_user, make_listing
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    insert_booking(
        database,
        listing_id,
        "2026-11-10",
        "2026-11-13",
        status="pending",
        owner_id=host["_id"],
    )
    login(client, host)

    bookings = client.get(bookings_url(listing_id))
    assert bookings.status_code == 200
    assert bookings.json()[0]["status"] == "pending"

    availability = client.get(
        f"/api/listings/{listing_id}/availability",
        params={"start_date": "2026-11-01", "end_date": "2026-12-01"},
    )
    assert availability.status_code == 200
    assert availability.json()["unavailable_ranges"] == []


# API errors


def test_database_failure_during_block_creation_returns_503(
    client, database, make_user, make_listing, monkeypatch
):
    host = make_user()
    listing_id = make_listing(owner_id=host["_id"])
    login(client, host)

    def unavailable(*_args, **_kwargs):
        raise PyMongoError("no connection")

    monkeypatch.setattr("app.host.unavailable_ranges", unavailable)

    response = post_block(client, listing_id)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
    assert "no connection" not in response.text
